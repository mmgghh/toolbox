"""Combine raster images into one PDF."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Optional

import click

from pytoolbox.core.options import CONTEXT_SETTINGS, quiet_option, version_option


def _render_pdf(images: tuple[Path, ...], dpi: int) -> bytearray:
    try:
        from fpdf import FPDF
        from PIL import Image, ImageOps
    except ImportError as exc:
        raise click.ClickException(
            "Image conversion requires fpdf2 and Pillow. "
            "From the Toolbox checkout, run `python -m pip install '.[pdf]'`."
        ) from exc

    pdf = FPDF(unit="pt")
    pdf.set_auto_page_break(False)
    for source in images:
        try:
            with source.open("rb") as file, Image.open(file) as image:
                image.load()
                raster = BytesIO()
                if image.format == "JPEG" and image.mode in ("RGB", "L") and image.getexif().get(274, 1) == 1:
                    file.seek(0)
                    raster.write(file.read())
                    width, height = image.size
                else:
                    oriented = ImageOps.exif_transpose(image)
                    has_alpha = "A" in oriented.getbands() or "transparency" in oriented.info
                    width, height = oriented.size
                    # The PNG header keeps the dimensions in fpdf2's image cache key.
                    oriented.convert("RGBA" if has_alpha else "RGB").save(
                        raster, format="PNG", compress_level=0
                    )
                raster.seek(0)
                page_width = width * 72 / dpi
                page_height = height * 72 / dpi
                pdf.add_page(format=(page_width, page_height))
                pdf.image(raster, x=0, y=0, w=page_width, h=page_height)
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            raise click.ClickException(f"Cannot convert {source}: {exc}") from exc

    return pdf.output()


@click.command("img2pdf", context_settings=CONTEXT_SETTINGS)
@click.argument(
    "images", nargs=-1, required=True, type=click.Path(exists=True, dir_okay=False, path_type=Path)
)
@click.option(
    "-o", "--output", type=click.Path(dir_okay=False, path_type=Path), help="Path to the combined PDF."
)
@click.option(
    "--dpi", type=click.IntRange(min=1), default=150, show_default=True, help="Pixels per inch on each page."
)
@quiet_option
@version_option
def img2pdf_cli(images: tuple[Path, ...], output: Optional[Path], dpi: int, quiet: bool) -> None:
    """Combine images into one PDF in the order given.

    Each input contributes one page sized to the image. For images with
    multiple frames, the first frame is used. The output defaults to the
    input path with a .pdf extension for one image, or images.pdf in the
    current directory for multiple images. Existing files are protected.

    \b
    Examples:
      pyimg2pdf scan.png
      pyimg2pdf receipt1.jpg receipt2.jpg receipt3.jpg -o receipts.pdf
    """
    destination = output or (images[0].with_suffix(".pdf") if len(images) == 1 else Path("images.pdf"))
    if destination.exists() or destination.is_symlink():
        raise click.ClickException(f"Output file already exists: {destination}")

    data = _render_pdf(images, dpi)
    try:
        handle = destination.open("xb")
        try:
            with handle:
                handle.write(data)
        except BaseException:
            destination.unlink(missing_ok=True)
            raise
    except FileExistsError as exc:
        raise click.ClickException(f"Output file already exists: {destination}") from exc
    except OSError as exc:
        raise click.ClickException(f"Cannot write {destination}: {exc}") from exc

    if not quiet:
        click.echo(f"Wrote {destination} ({len(images)} {'page' if len(images) == 1 else 'pages'})")


if __name__ == "__main__":  # pragma: no cover
    img2pdf_cli()
