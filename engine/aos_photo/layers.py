"""Local 8-bit sRGB layered Photoshop copies. The application never imports PSDs."""

from aos_engine.pipeline import srgb_icc
from psd_tools import PSDImage
from psd_tools.constants import Compression, Resource
from psd_tools.psd.image_resources import ImageResource


def write_layers(path, composite, layers):
    """Store the reviewed opaque RGB composite and the corresponding ordered pixel layers."""
    if (
        composite.mode != "RGB"
        or max(composite.size) > 30000
        or composite.width * composite.height > 50_000_000
    ):
        raise ValueError("Choose an RGB canvas up to 50 MP and 30,000 pixels per side.")
    doc = PSDImage.frompil(composite, compression=Compression.RLE)
    doc.image_resources[Resource.ICC_PROFILE] = ImageResource(
        key=Resource.ICC_PROFILE, data=srgb_icc()
    )
    for name, image, x, y in layers:
        doc.create_pixel_layer(
            image, name=name, left=x, top=y, compression=Compression.RLE
        )
    # The merged preview was rendered by Studio. Use the public binary writer
    # to retain those exact pixels without recompositing the document.
    with path.open("wb") as stream:
        doc.low_level.write(stream)
        stream.flush()
