import numpy as np
from skimage.transform import resize
import gstools as gs
from scipy.optimize import curve_fit
from scipy.ndimage import binary_dilation


def make_orthogonal(img):
    """Mirror and tile the input array to give it orthogonal periodicity.

    This works for arrays of arbitrary dimensionality by concatenating the
    array with its flipped version along each axis (processing axes from
    last to first).
    """
    arr = np.asarray(img)
    for axis in reversed(range(arr.ndim)):
        arr = np.concatenate([arr, np.flip(arr, axis=axis)], axis=axis)
    return arr


class DampedOscillationCovariance(gs.CovModel):
    """Damped Oscillation covariance model.

    Args:
        dim (int): Dimension of the model.
        var (float): Variance of the model.
        len_scale (float): Correlation length scale.
        freq (float): Frequency of oscillations.
        damp (float): Damping factor.
    """

    def __init__(self, dim=2, var=1, len_scale=1, amp=0.1, freq=0.1, damp=0.1):
        super().__init__(dim=dim, var=var, len_scale=len_scale)
        self.amp = amp
        self.freq = freq
        self.damp = damp

    def _variogram(self, h, var, len_scale, amp, freq, damp):
        """Actually evaluate the variogram with given parameters.
        Args:
            h (np.ndarray): Lag distances.
            var (float): Variance.
            len_scale (float): Correlation length scale.
            amp (float): Amplitude of oscillations.
            freq (float): Frequency of oscillations.
            damp (float): Damping factor.

        """
        a = var * (1.0 - np.exp(-h / len_scale))
        b = amp * np.exp(-damp * h) * np.sin(2 * np.pi * freq * h)
        return a + b

    def variogram(self, h):
        """Evaluate the variogram at given lag distances.
        Args:
            h (np.ndarray): Lag distances.
        """
        return self._variogram(
            h, self.var, self.len_scale, self.amp, self.freq, self.damp
        )

    def fit(self, r, c):
        """Fit the model to given variogram data.

        Args:
            r (np.ndarray): Radii.
            c (np.ndarray): Variogram values.
        """
        popt, _ = curve_fit(
            self._variogram,
            r,
            c,
            p0=[self.var, self.len_scale, self.amp, self.freq, self.damp],
            bounds=(0, np.inf),
        )
        self.var, self.len_scale, self.amp, self.freq, self.damp = popt
        return self


class EmpiricalCovariance(gs.CovModel):
    """Empirical covariance model from given data.

    Args:
        dim (int): Dimension of the model.
        r (np.ndarray): Radii.
        c (np.ndarray): Variogram values.
    """

    def __init__(self, dim=2, r=None, c=None):
        super().__init__(dim=dim)
        self.r = r
        self.c = c

    def variogram(self, h):
        cov = np.interp(h, self.r, self.c, left=self.c[0], right=self.c[-1])
        return cov


class StructureGenerator:
    """
    Base class for structure generators.

    Keyword Args:
        random_seed (int): Seed for the random number generator. Defaults to None.
    """

    def __init__(self, random_seed=None):
        self.rng = np.random.default_rng(random_seed)

    def _sample_value(self, v):
        """
        Either return a value if it's a scalar or sample from a uniform distribution if it's a list.

        Args:
            v (float or list): Value or range to sample
        """
        if isinstance(v, list) and len(v) == 2:
            return self.rng.uniform(v[0], v[1])
        else:
            return v

    def __iter__(self):
        return self

    def __next__(self):
        return self.next()

    def next(self):
        return self.sample()

    def sample(self):
        """Generate the next structure.

        Returns:
            np.ndarray: An array of shape `self.N` with random bool values.
        """
        raise NotImplementedError("Subclasses must implement this method.")


class GenerativeStructureGenerator(StructureGenerator):
    """
    Makes new structures from scratch

    Args:
        N (list): Size of the generated structures in each dimension
    """

    def __init__(self, N, random_seed=None):
        super().__init__(random_seed=random_seed)
        if len(N) < 1:
            raise ValueError("N must be a list with at least one dimension.")
        self.N = N
        self.rng = np.random.default_rng(random_seed)

    @property
    def dim(self):
        """Dimension of the generated structures."""
        return len(self.N)

    @property
    def nx(self):
        """Number of grid points in the x-direction."""
        return self.N[0]

    @property
    def ny(self):
        """Number of grid points in the y-direction."""
        if self.dim < 2:
            return 0
        return self.N[1]

    @property
    def nz(self):
        """Number of grid points in the z-direction."""
        if self.dim < 3:
            return 0
        return self.N[2]


class TwoPointGenerator(GenerativeStructureGenerator):
    """Generate structures based on two point correlations.

    Args:
        N (list): Size of the generated structures in each dimension.
        reference_image (np.ndarray): 2D binary array representing the reference structure.

    Keyword Args:
        random_seed (int): Seed for the random number generator. Defaults to None.
        l_guess (float): Initial guess for the correlation length scale. Defaults to 5.0.
        radial_mask (float): Maximum radius to consider for fitting. Defaults to None.
    """

    def __init__(
        self, N, reference_image, random_seed=None, l_guess=5.0, radial_mask=None
    ):
        super().__init__(N, random_seed=random_seed)

        if self.dim != 2:
            raise ValueError(
                "TwoPointGenerator only supports 2D structures for the moment."
            )

        self.l_guess = l_guess
        self.reference_image = self.standardize_image(reference_image)
        self.acov, self.mean, self.var = self.image_statistics(self.reference_image)
        self.r, self.c = self.radial_average_variogram(self.acov)

        self.model = self.fit_model(self.r, self.c, radial_mask=radial_mask)
        self.generator = gs.SRF(self.model)

    def standardize_image(self, image):
        """Standardize the reference image to the desired size.

        Args:
            image (np.ndarray): 2D binary array.

        Returns:
            np.ndarray: Standardized 2D binary array.
        """
        img_resized = resize(
            image.astype(float),
            (self.nx, self.ny),
            order=1,
            mode="reflect",
            anti_aliasing=True,
        )
        img_binary = img_resized > 0.5
        return img_binary.astype(bool)

    def image_statistics(self, image):
        """Calculate the empirical coveriance, mean, and variance of the image.

        Args:
            image (np.ndarray): 2D binary array.
        """
        img = image.astype(float)
        mean = np.mean(img)
        F = np.fft.fft2(img - mean)
        acov = np.fft.fftshift(
            np.real(np.fft.ifft2(F * np.conj(F))) / (img.shape[0] * img.shape[1])
        )
        var = acov[img.shape[0] // 2, img.shape[1] // 2]
        return acov, mean, var

    def radial_average_variogram(self, acov):
        """Compute the radial average of the autocovariance and convert to variogram.

        Args:
            acov (np.ndarray): 2D autocovariance array.

        Returns:
            tuple: Radii and corresponding averaged values.
        """
        x, y = np.indices(acov.shape)
        center = np.array(acov.shape) // 2
        r = np.sqrt((x - center[0]) ** 2 + (y - center[1]) ** 2)
        r = r.astype(int)

        tbin = np.bincount(r.ravel(), acov.ravel())
        nr = np.bincount(r.ravel())
        radialprofile = tbin / nr
        variogram = radialprofile[0] - radialprofile
        return np.arange(r.max() + 1), variogram

    def fit_model(self, r, c, radial_mask=None):
        """Fit a Gaussian model to the radial average.

        Args:
            r (np.ndarray): Radii.
            c (np.ndarray): Variogram values.

        Keyword Args:
            radial_mask (float): Maximum radius to consider for fitting. Defaults to None.

        Returns:
            gstools.CovModel: Fitted covariance model.
        """
        # Mask off beyond some range
        if radial_mask is not None:
            mask = r <= radial_mask
            r = r[mask]
            c = c[mask]

        model = DampedOscillationCovariance(dim=2)
        model.fit(r, c)

        return model

    def sample(self):
        """Generate a new structure matching the target 2-point correlation.

        Returns:
            np.ndarray: A 2D array of shape (nx, ny) with random bool values.
        """
        x = np.arange(self.nx)
        y = np.arange(self.ny)
        field = self.generator.structured([x, y], seed=self.rng.integers(0, 1e9))

        z = (field - np.mean(field)) / np.std(field)
        thresh = np.quantile(z, 1 - self.mean)

        generated = (z > thresh).astype(bool)

        return generated


class SpinodalGenerator(GenerativeStructureGenerator):
    """Generate structures based on spinodal decomposition.

    Args:
        N (list): Size of the generated structures in each dimension.
        vf (float or list): Volume fraction of phase A or range for random samples.
        l (float or list): Characteristic length scale or range for random samples.
        bandwidth (float or list): Bandwidth of the spinodal structure or range for random samples.

    Keyword Args:
        random_seed (int): Seed for the random number generator. Defaults to None.
    """

    def __init__(self, N, vf, l, bandwidth, random_seed=None):
        super().__init__(N, random_seed=random_seed)
        self.vf_input = vf
        self.l_input = l
        self.bandwidth_input = bandwidth

    def sample(self):
        """Sample parameters for the next structure.

        Returns:
            np.ndarray: An array of shape `self.N` with random bool values.
        """
        # Sample the parameters
        vf = self._sample_value(self.vf_input)
        l = self._sample_value(self.l_input)
        bandwidth = self._sample_value(self.bandwidth_input)

        # Build k-vectors for each dimension and compute spectral magnitude
        ks = [2.0 * np.pi * np.fft.fftfreq(n) for n in self.N]
        K_components = np.meshgrid(*ks, indexing="ij")
        K_mag = np.zeros_like(K_components[0])
        for K in K_components:
            K_mag = K_mag + K**2
        K_mag = np.sqrt(K_mag)

        k0 = 2.0 * np.pi / l
        sigma_k = bandwidth * k0

        assert sigma_k > 0.0
        amplitude_spectrum = np.exp(-0.5 * ((K_mag - k0) / sigma_k) ** 2)
        amplitude_spectrum[K_mag == 0] = 0.0

        g = self.rng.normal(size=tuple(self.N))
        g_hat = np.fft.fftn(g)

        amp_filter = np.sqrt(amplitude_spectrum)
        h_hat = g_hat * amp_filter

        h = np.fft.ifftn(h_hat).real
        h = (h - np.mean(h)) / np.std(h)

        T = np.quantile(h, 1 - vf)
        img = h > T

        return img


class EllipseGenerator(GenerativeStructureGenerator):
    """Generate 2D structures from randomly placed ellipses.

    This was produced by Brennon and ChatGPT before merging with Fabios new generators.
    During merging with Fabios codes, it might need to be deleted or just renamed. 

    Args:
        N (list): Size of the generated structure. Must contain two dimensions.
        vf (float or list): Approximate volume fraction of material A.
        min_size (float or list): Minimum full major-axis size in pixels.
        max_size (float or list): Maximum full major-axis size in pixels.

    Keyword Args:
        aspect_ratio (float or list): Minimum and maximum major/minor-axis ratio.
        remove_edge_ellipses (bool): Do not add ellipses touching the edge.
        remove_overlapping_ellipses (bool): Do not add ellipses overlapping an
            already added ellipse.
        edge_buffer (float): Minimum pixel-space clearance between each
            inclusion and the outer domain boundary.
        ellipse_buffer (float): Minimum pixel-space clearance around each
            accepted ellipse and the protected pre-fracture corridor.
        prefracture_length_fraction (float): Fraction of the width occupied by
            a protected, left-entering pre-fracture corridor. Set to zero to
            disable it.
        prefracture_y_fraction (float): Vertical position of the corridor
            center, measured as a fraction of the image height.
        material_exclusion_width (float): Width of the protected material
            exclusion corridor in pixels. This does not set the Raccoon
            phase-field crack width.
        inclusion_material (str): Material represented by the ellipses, either
            ``"A"`` or ``"B"``. The other material is the matrix. Defaults to
            ``"A"`` for backward compatibility.
        random_seed (int): Seed for the random number generator. Defaults to None.
    """

    def __init__(
        self,
        N,
        vf,
        min_size,
        max_size,
        aspect_ratio=1.0,
        remove_edge_ellipses=True,
        remove_overlapping_ellipses=False,
        edge_buffer=0.0,
        ellipse_buffer=0.0,
        prefracture_length_fraction=0.0,
        prefracture_y_fraction=0.5,
        material_exclusion_width=0.0,
        inclusion_material="A",
        random_seed=None,
    ):
        super().__init__(N, random_seed=random_seed)
        if self.dim != 2:
            raise ValueError("EllipseGenerator only supports 2D structures.")
        if min_size <= 0 or max_size < min_size:
            raise ValueError("Require 0 < min_size <= max_size.")
        if isinstance(aspect_ratio, list):
            if len(aspect_ratio) != 2 or aspect_ratio[0] < 1 or aspect_ratio[1] < aspect_ratio[0]:
                raise ValueError("aspect_ratio must be a range with values >= 1.")
        elif aspect_ratio < 1:
            raise ValueError("aspect_ratio must be at least 1.")

        self.vf_input = vf
        self.min_size = min_size
        self.max_size = max_size
        self.aspect_ratio = aspect_ratio
        self.remove_edge_ellipses = remove_edge_ellipses
        self.remove_overlapping_ellipses = remove_overlapping_ellipses
        if edge_buffer < 0:
            raise ValueError("edge_buffer must be non-negative.")
        self.edge_buffer = edge_buffer
        if ellipse_buffer < 0:
            raise ValueError("ellipse_buffer must be non-negative.")
        self.ellipse_buffer = ellipse_buffer
        if not 0 <= prefracture_length_fraction <= 1:
            raise ValueError("prefracture_length_fraction must be between 0 and 1.")
        if not 0 <= prefracture_y_fraction <= 1:
            raise ValueError("prefracture_y_fraction must be between 0 and 1.")
        if material_exclusion_width < 0:
            raise ValueError("material_exclusion_width must be non-negative.")
        if prefracture_length_fraction > 0 and material_exclusion_width == 0:
            raise ValueError(
                "material_exclusion_width must be positive when the pre-fracture is enabled."
            )
        self.prefracture_length_fraction = prefracture_length_fraction
        self.prefracture_y_fraction = prefracture_y_fraction
        self.material_exclusion_width = material_exclusion_width
        if inclusion_material not in {"A", "B"}:
            raise ValueError("inclusion_material must be either 'A' or 'B'.")
        self.inclusion_material = inclusion_material

    def _clearance_footprint(self):
        """Return a circular footprint for the configured pixel clearance."""
        radius = int(np.ceil(self.ellipse_buffer))
        coordinates = np.arange(-radius, radius + 1)
        x, y = np.meshgrid(coordinates, coordinates, indexing="ij")
        return x**2 + y**2 <= self.ellipse_buffer**2

    def prefracture_mask(self):
        """Return the protected left-entering pre-fracture corridor.

        The mesh generator currently accepts only a binary two-material image,
        so this mask reserves the corridor during ellipse placement rather than
        introducing an unsupported third material. It is exposed for preview
        and validation tools.
        """
        mask = np.zeros((self.nx, self.ny), dtype=bool)
        if self.prefracture_length_fraction == 0:
            return mask
        x_end = max(1, int(np.ceil(self.nx * self.prefracture_length_fraction)))
        center_y = self.ny * self.prefracture_y_fraction
        half_width = self.material_exclusion_width / 2
        y0 = max(0, int(np.floor(center_y - half_width)))
        y1 = min(self.ny, int(np.ceil(center_y + half_width)))
        mask[:x_end, y0:y1] = True
        return mask

    def sample(self):
        """Generate a structure containing randomly placed ellipses."""
        vf = self._sample_value(self.vf_input)
        if not 0 <= vf <= 1:
            raise ValueError("vf must be between 0 and 1.")

        img = np.zeros(tuple(self.N), dtype=bool)
        protected = self.prefracture_mask()
        if self.ellipse_buffer:
            footprint = self._clearance_footprint()
            protected = binary_dilation(protected, structure=footprint)
        # ``vf`` retains its original meaning: the volume fraction of material
        # A. When material B is selected as the inclusion phase, the ellipses
        # therefore occupy the complementary fraction.
        ellipse_vf = vf if self.inclusion_material == "A" else 1.0 - vf
        target_pixels = int(np.prod(self.N) * ellipse_vf)
        if target_pixels == 0:
            return img if self.inclusion_material == "A" else ~img

        # Limit attempts so that very restrictive non-overlap settings terminate.
        for _ in range(10000):
            major = self._sample_value(self.min_size if self.min_size == self.max_size else [self.min_size, self.max_size])
            ratio = self._sample_value(self.aspect_ratio)
            minor = major / ratio
            angle = self.rng.uniform(0.0, 2.0 * np.pi)

            # A rotated ellipse fits inside its axis-aligned bounding box with
            # these half-widths.  Use this for edge rejection and center sampling.
            cos_angle = np.cos(angle)
            sin_angle = np.sin(angle)
            half_x = 0.5 * np.sqrt((major * cos_angle) ** 2 + (minor * sin_angle) ** 2)
            half_y = 0.5 * np.sqrt((major * sin_angle) ** 2 + (minor * cos_angle) ** 2)
            if self.remove_edge_ellipses and (
                half_x >= self.nx / 2 or half_y >= self.ny / 2
            ):
                continue

            edge_clearance = self.edge_buffer if self.remove_edge_ellipses else 0.0
            if half_x + edge_clearance >= self.nx / 2 or half_y + edge_clearance >= self.ny / 2:
                continue
            if self.remove_edge_ellipses:
                x_center = self.rng.uniform(half_x + edge_clearance, self.nx - half_x - edge_clearance)
                y_center = self.rng.uniform(half_y + edge_clearance, self.ny - half_y - edge_clearance)
            else:
                x_center = self.rng.uniform(0.0, self.nx)
                y_center = self.rng.uniform(0.0, self.ny)
            x0 = max(0, int(np.floor(x_center - half_x)))
            x1 = min(self.nx, int(np.ceil(x_center + half_x + 1)))
            y0 = max(0, int(np.floor(y_center - half_y)))
            y1 = min(self.ny, int(np.ceil(y_center + half_y + 1)))

            x, y = np.meshgrid(np.arange(x0, x1), np.arange(y0, y1), indexing="ij")
            dx = x - x_center
            dy = y - y_center
            ellipse = (
                ((dx * cos_angle + dy * sin_angle) / (major / 2)) ** 2
                + ((-dx * sin_angle + dy * cos_angle) / (minor / 2)) ** 2
                <= 1
            )
            candidate = np.zeros_like(img)
            candidate[x0:x1, y0:y1] = ellipse

            if self.remove_edge_ellipses and self.edge_buffer > 0:
                edge_pixels = int(np.ceil(self.edge_buffer))
                if (
                    np.any(candidate[:edge_pixels, :])
                    or np.any(candidate[-edge_pixels:, :])
                    or np.any(candidate[:, :edge_pixels])
                    or np.any(candidate[:, -edge_pixels:])
                ):
                    continue

            if self.remove_overlapping_ellipses:
                occupied = binary_dilation(img, structure=footprint) if self.ellipse_buffer else img
                if np.any(occupied & candidate):
                    continue
            if np.any(protected & candidate):
                continue
            img |= candidate
            if np.count_nonzero(img) >= target_pixels:
                break

        # The internal image convention is True = material A. Ellipses are
        # generated as True first, then inverted when material B is selected
        # as the inclusion phase. This keeps the mesh/material-A convention
        # unchanged while making the phase assignment explicit in configs.
        return img if self.inclusion_material == "A" else ~img


class RandomGenerator(GenerativeStructureGenerator):
    """Generate random structures of a given shape.

    Args:
        N (list): Size of the generated structures in each dimension.
        vf (float or list): Volume fraction of phase A or range for random samples.

    Keyword Args:
        random_seed (int): Seed for the random number generator. Defaults to None.
    """

    def __init__(self, N, vf, random_seed=None):
        super().__init__(N, random_seed=random_seed)
        self.vf_input = vf

    def sample(self):
        """Generate the next random structure via hierarchical sampling.

        Returns:
            np.ndarray: An array of shape `self.N` with random bool values.
        """
        # First select the volume fraction of phase A
        vf = self._sample_value(self.vf_input)
        total = int(np.prod(self.N))
        nf = int(total * vf)
        # Handle trivial cases explicitly
        if nf <= 0:
            return np.zeros(tuple(self.N), dtype=bool)
        if nf >= total:
            return np.ones(tuple(self.N), dtype=bool)

        # Then sample a hierarchical random structure across arbitrary dimensions
        inds = self.rng.choice(total, size=nf, replace=False)
        img = np.zeros((total,), dtype=bool)
        img[inds] = True
        return img.reshape(tuple(self.N))


class FromNumpyGenerator(StructureGenerator):
    """
    Just read a npy file.  The assumption is the first axis is the number of structures and then the rest are the dimensions.

    Args:
        filename (str): Path to the .npy file containing the structures.
    """

    def __init__(self, filename, random_seed=None):
        super().__init__(random_seed=random_seed)
        self.data = np.load(filename)
        self.index = 0
        self.total = self.data.shape[0]

    def sample(self):
        """Generate the next structure from the loaded data.

        Returns:
            np.ndarray: An array of shape corresponding to the loaded structures.
        """
        if self.index >= self.total:
            self.index = 0  # Reset to the beginning if we reach the end
        generated = self.data[self.index]
        self.index += 1
        return generated
