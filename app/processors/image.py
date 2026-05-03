import io
import logging
from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger(__name__)

def resize_image(image: Image.Image, max_size: int = 768) -> Image.Image:
    """Resize image so its longest side does not exceed max_size."""
    if max(image.size) > max_size:
        image.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
    return image

def add_label(image: Image.Image, text: str) -> Image.Image:
    """Add a numerical label to the top-left corner of the image."""
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("arial.ttf", size=int(image.height * 0.1))
    except IOError:
        font = ImageFont.load_default()
        
    text_bbox = draw.textbbox((0, 0), text, font=font)
    text_width = text_bbox[2] - text_bbox[0]
    text_height = text_bbox[3] - text_bbox[1]
    
    # Draw background rectangle
    margin = 10
    bg_rect = [0, 0, text_width + margin * 2, text_height + margin * 2]
    draw.rectangle(bg_rect, fill="black")
    
    # Draw text
    draw.text((margin, margin), text, fill="white", font=font)
    return image

def merge_images_to_grid(image_bytes_list: list[bytes]) -> bytes:
    """Merge 4 to 6 images into a grid (2x2 or 3x2)."""
    if not image_bytes_list:
        raise ValueError("Empty image list")
    
    # Load and process images
    images = []
    for i, img_bytes in enumerate(image_bytes_list):
        try:
            img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
            img = resize_image(img, 768)
            img = add_label(img, str(i + 1))
            images.append(img)
        except Exception as e:
            logger.error("Failed to process image %d: %s", i, e)
            
    if not images:
        raise ValueError("No valid images to merge")
        
    # Calculate grid size
    num_images = len(images)
    cols = 2
    rows = (num_images + cols - 1) // cols
    
    # Find max width and height among all images
    max_w = max(img.width for img in images)
    max_h = max(img.height for img in images)
    
    # Create blank grid image
    grid_img = Image.new("RGB", (cols * max_w, rows * max_h), color="black")
    
    # Paste images into grid
    for i, img in enumerate(images):
        col = i % cols
        row = i // cols
        
        # Center image in its cell
        x = col * max_w + (max_w - img.width) // 2
        y = row * max_h + (max_h - img.height) // 2
        
        grid_img.paste(img, (x, y))
        
    # Final resize to ensure grid itself isn't too huge (e.g. keeping within 1536x1536)
    grid_img = resize_image(grid_img, 1536)
        
    # Save to bytes
    out_io = io.BytesIO()
    grid_img.save(out_io, format="JPEG", quality=85)
    return out_io.getvalue()
