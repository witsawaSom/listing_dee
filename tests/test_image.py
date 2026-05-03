import io
from PIL import Image
from app.processors.image import merge_images_to_grid

def test_merge_images_to_grid():
    # Create 4 dummy images
    images = []
    for color in ["red", "green", "blue", "yellow"]:
        img = Image.new("RGB", (800, 600), color=color)
        out_io = io.BytesIO()
        img.save(out_io, format="JPEG")
        images.append(out_io.getvalue())
        
    # Test merge
    grid_bytes = merge_images_to_grid(images)
    assert len(grid_bytes) > 0
    
    # Load back to check size
    result_img = Image.open(io.BytesIO(grid_bytes))
    assert result_img.width <= 1536
    assert result_img.height <= 1536
    
    print(f"Test passed! Grid size: {result_img.size}")

if __name__ == "__main__":
    test_merge_images_to_grid()
