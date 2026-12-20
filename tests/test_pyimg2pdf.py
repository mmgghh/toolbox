import pytest
from click.testing import CliRunner

from pytoolbox.cli import toolbox

Image = pytest.importorskip("PIL.Image")


def test_combines_images_in_order_and_preserves_jpeg(tmp_path):
    pypdf = pytest.importorskip("pypdf")
    jpeg = tmp_path / "photo.jpg"
    png = tmp_path / "rotated.png"
    output = tmp_path / "combined.pdf"
    Image.new("RGB", (200, 100), "red").save(jpeg)
    exif = Image.Exif()
    exif[274] = 6
    Image.new("RGBA", (90, 60), (0, 0, 255, 128)).save(png, exif=exif)

    result = CliRunner().invoke(toolbox, ["img2pdf", str(jpeg), str(png), "--dpi", "72", "-o", str(output)])

    assert result.exit_code == 0, result.output
    first, second = pypdf.PdfReader(output).pages
    assert (first.mediabox.width, first.mediabox.height) == (200, 100)
    assert (second.mediabox.width, second.mediabox.height) == (60, 90)
    (first_image,) = first["/Resources"]["/XObject"].values()
    assert first_image.get_object().get_data() == jpeg.read_bytes()


def test_rejects_bad_image_and_protects_existing_output(tmp_path):
    image = tmp_path / "image.png"
    bad_image = tmp_path / "unreadable.png"
    output = image.with_suffix(".pdf")
    Image.new("L", (40, 30)).save(image)
    bad_image.write_text("invalid image", encoding="utf-8")
    runner = CliRunner()

    result = runner.invoke(toolbox, ["img2pdf", str(image), str(bad_image), "-o", str(output)])
    assert result.exit_code == 1
    assert str(bad_image) in result.output
    assert not output.exists()

    result = runner.invoke(toolbox, ["img2pdf", str(image)])
    assert result.exit_code == 0, result.output
    original = output.read_bytes()
    result = runner.invoke(toolbox, ["img2pdf", str(image), "--dpi", "72"])
    assert result.exit_code == 1
    assert "already exists" in result.output
    assert output.read_bytes() == original


def test_images_with_identical_pixels_keep_their_dimensions(tmp_path):
    pypdf = pytest.importorskip("pypdf")
    wide = tmp_path / "wide.png"
    tall = tmp_path / "tall.png"
    output = tmp_path / "combined.pdf"
    Image.new("RGB", (100, 50), "red").save(wide)
    Image.new("RGB", (50, 100), "red").save(tall)

    result = CliRunner().invoke(toolbox, ["img2pdf", str(wide), str(tall), "-o", str(output)])

    assert result.exit_code == 0, result.output
    wide_page, tall_page = pypdf.PdfReader(output).pages
    assert wide_page.images[0].image.size == (100, 50)
    assert tall_page.images[0].image.size == (50, 100)
