"""
Converts the GPT storyboard JSON into a Shotstack API compatible JSON payload.
"""

from typing import Any, Dict, List

def _create_text_clip(text: str, start: float, length: float, color: str, size: int, align_y: float, align_x: float = 0, transition_in: str = "fade", transition_out: str = "fade", has_bg: bool = False, stroke_width: int = 5, width: int = 400, height: int = 72) -> Dict[str, Any]:
    clip: Dict[str, Any] = {
        "asset": {
            "type": "text",
            "text": text,
            "alignment": {
                "horizontal": "center",
                "vertical": "center"
            },
            "font": {
                "color": color,
                "family": "Itim",
                "size": int(size),
                "lineHeight": 1
            },
            "width": width,
            "height": height,
        },
        "start": start,
        "length": length,
        "offset": {
            "x": align_x,
            "y": align_y
        },
        "position": "center",
        "transition": {}
    }

    if transition_in:
        clip["transition"]["in"] = transition_in
    if transition_out:
        clip["transition"]["out"] = transition_out
    
    if has_bg:
        clip["asset"]["background"] = {
            "color": "#ffffff",
            "borderRadius": 18,
            "padding": 0
        }
        # cta doesn't have stroke usually in the template
    else:
        clip["asset"]["stroke"] = {
            "width": stroke_width,
            "color": "#000000"
        }

    return clip

def _create_image_clip(src: str, start: float, length: float, effect: str, trans_in: str, offset_x: float, offset_y: float, scale: float = 1.0) -> Dict[str, Any]:
    clip: Dict[str, Any] = {
        "asset": {
            "type": "image",
            "src": src
        },
        "start": start,
        "length": length,
        "transition": {
            "in": trans_in
        },
        "position": "center"
    }
    if effect:
        clip["effect"] = effect
    if offset_x != 0 or offset_y != 0:
        clip["offset"] = {
            "x": offset_x,
            "y": offset_y
        }
    if scale != 1.0:
        clip["scale"] = scale
        
    return clip

def build_shotstack_json(storyboard: Dict[str, Any]) -> Dict[str, Any]:
    """Convert GPT storyboard structure to Shotstack JSON payload."""
    
    scenes = storyboard.get("scene", [])
    
    text_clips = []
    image_clips = []
    
    # Pre-calculate timings if we strictly follow the 6-scene 24s structure
    # hook, detail, image1, image2, image3, cta
    scene_templates = [
        {"name": "hook", "start": 0, "length": 4, "img_effect": "slideLeft", "img_in": "fade", "img_x": 0.103, "img_y": 0, "img_scale": 1.002},
        {"name": "detail", "start": 4, "length": 4, "img_effect": "slideLeft", "img_in": "zoom", "img_x": 0.07, "img_y": 0, "img_scale": 1.0},
        {"name": "image1", "start": 8, "length": 4, "img_effect": "slideUp", "img_in": "fade", "img_x": 0, "img_y": -0.254, "img_scale": 1.0},
        {"name": "image2", "start": 12, "length": 4, "img_effect": "slideUp", "img_in": "fade", "img_x": 0, "img_y": -0.254, "img_scale": 1.0},
        {"name": "image3", "start": 16, "length": 4, "img_effect": "slideUp", "img_in": "fade", "img_x": 0, "img_y": -0.254, "img_scale": 1.0},
        {"name": "cta", "start": 20, "length": 4, "img_effect": "zoomIn", "img_in": "slideDown", "img_x": 0, "img_y": 0, "img_scale": 1.0},
    ]
    
    # We will map whatever scenes GPT returned to our 6 slots
    current_time = 0.0
    
    for i, meta in enumerate(scene_templates):
        if i < len(scenes):
            scene = scenes[i]
        else:
            break
            
        start = meta["start"]
        length = meta["length"]
        total_len = length + 0.01  # as per template padding (4.01)
        
        # 1. IMAGE CLIP
        img_src = scene.get("image", "")
        if img_src:
            image_clips.append(_create_image_clip(
                src=img_src, 
                start=start, 
                length=total_len, 
                effect=meta["img_effect"], 
                trans_in=meta["img_in"], 
                offset_x=meta["img_x"], 
                offset_y=meta["img_y"], 
                scale=meta["img_scale"]
            ))
            
        # 2. TEXT CLIPS
        titles = scene.get("title", [])
        
        if meta["name"] == "hook":
            # 3 lines expected
            # Text 1
            if len(titles) > 0:
                text_clips.append(_create_text_clip(titles[0].get("text", ""), start, length, color="#ffffff", size=80, align_y=0.354, transition_in="zoom", width=549, stroke_width=5))
            # Text 2
            if len(titles) > 1:
                text_clips.append(_create_text_clip(titles[1].get("text", ""), start, length, color="#fff700", size=100, align_y=0.257, transition_in="carouselLeft", width=400, stroke_width=5))
            # Text 3
            if len(titles) > 2:
                text_clips.append(_create_text_clip(titles[2].get("text", ""), start, length, color="#ffffff", size=60, align_y=0.158, align_x=0.001, transition_in="zoom", width=515, stroke_width=5))
                
        elif meta["name"] == "detail":
            # Just take the first line and apply the "📌" prepended style
            txt = titles[0].get("text", "") if titles else ""
            if "bts" in txt.lower() or "mrt" in txt.lower() or "รถไฟฟ้า" in txt:
                icon = "📌"
            elif "เรียน" in txt or "มหาลัย" in txt or "ม." in txt:
                icon = "🎓"
            elif "สัตว์" in txt or "pet" in txt.lower():
                icon = "🐾"
            else:
                icon = "💰"
            
            val = f"{icon}{txt}"
            text_clips.append(_create_text_clip(val, start, length, color="#ffffff", size=60, align_y=-0.095, align_x=0.079, transition_in="fade", width=400, stroke_width=4))
            
        elif meta["name"].startswith("image"):
            # Image text with checkmark
            txt = titles[0].get("text", "") if titles else ""
            val = f"✅{txt}"
            text_clips.append(_create_text_clip(val, start, length, color="#ffffff", size=60, align_y=0.03, align_x=-0.028, transition_in="fade", width=400, stroke_width=4))
            
        elif meta["name"] == "cta":
            # CTA text
            # Format: สนใจติดต่อ\nTel: {{เบอร์}}\nLine: {{id}}
            txt = titles[0].get("text", "สนใจติดต่อ") if titles else "สนใจติดต่อ"
            text_clips.append(_create_text_clip(txt, start, length, color="#000000", size=32, align_y=0.274, has_bg=True, width=400, height=200))

    payload = {
        "timeline": {
            "fonts": [
                {
                    "src": "https://shotstack-ingest-api-v1-sources.s3.ap-southeast-2.amazonaws.com/qtqut75sbj/zzz01kmb-6zhbe-kb1s7-tqs6w-mxga3t/source.ttf"
                }
            ],
            "background": "#F8F8F8",
            "tracks": [
                {
                    "clips": text_clips
                },
                {
                    "clips": image_clips
                }
            ]
        },
        "output": {
            "format": "mp4",
            "fps": 25,
            "size": {
                "width": 576,
                "height": 1024
            }
        }
    }
    
    return payload
