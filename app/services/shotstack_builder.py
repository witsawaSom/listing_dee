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

import random

def build_shotstack_json(listing: Dict[str, Any], image_urls: List[str]) -> Dict[str, Any]:
    """Convert Listing and Images directly to Shotstack JSON payload (8 scenes, 3s each = 24s total)."""
    
    text_clips = []
    image_clips = []
    
    processed_images = []
    # Ensure we have at least 5 images, duplicate the last one if not enough
    for item in image_urls:
        if isinstance(item, dict):
            processed_images.append({
                "storage_url": item.get("storage_url", ""),
                "ai_label": item.get("ai_label") or "ดูดี"
            })
        else:
            processed_images.append({
                "storage_url": str(item),
                "ai_label": "ห้องสวย"
            })
    
    while len(processed_images) < 5:
        if processed_images:
            processed_images.append(processed_images[-1])
        else:
            processed_images.append({
                "storage_url": "https://shotstack-assets.s3.ap-southeast-2.amazonaws.com/images/realestate1.jpg",
                "ai_label": "ห้องน่าอยู่"
            })
    images = processed_images[:5] # strictly 5
    
    condo_name = listing.get("condo_name") or "คอนโดสวย"
    if condo_name in ("Unknown", "null", "ไม่ระบุ"):
        condo_name = "คอนโดสวย"
        
    hook_str = listing.get("hook") or "คอนโดสวยพร้อมอยู่"
    if isinstance(hook_str, dict): # just in case structure wasn't flattened
        hook_text = hook_str.get("headline", "") or str(hook_str)
    else:
        hook_text = str(hook_str)

    contact_phone = listing.get("contact_phone") or ""
    contact_line = listing.get("contact_line") or ""
    area = listing.get("area") or ""
    price = str(listing.get("price") or "")
    
    # Use listing ID to create deterministic randomness so regenerations are stable
    listing_id = listing.get("listing_id", "default")
    random_gen = random.Random(listing_id)
    
    hook_template_id = random_gen.randint(1, 5)
    cta_template_id = random_gen.randint(1, 4)
    
    # ==========================
    # Scene 1: Hook (0-3s)
    # ==========================
    image_clips.append(_create_image_clip(images[0]["storage_url"], 0, 3.01, "slideLeft", "fade", 0.1, 0))
    
    # Hook Text variations
    if hook_template_id == 1:
        text_clips.append(_create_text_clip(hook_text, 0, 3, "#ffffff", 55, 0.35, transition_in="zoom", width=500, stroke_width=5))
    elif hook_template_id == 2:
        text_clips.append(_create_text_clip(hook_text, 0, 3, "#ffffff", 65, 0.25, transition_in="carouselLeft", width=450, stroke_width=5))
    elif hook_template_id == 3:
        text_clips.append(_create_text_clip(hook_text, 0, 3, "#ffffff", 50, 0.15, transition_in="fade", width=450, stroke_width=4, has_bg=True))
    elif hook_template_id == 4:
        text_clips.append(_create_text_clip(hook_text, 0, 3, "#ffffff", 60, -0.3, transition_in="slideUp", width=500, stroke_width=5))
    else: # 5
        text_clips.append(_create_text_clip(hook_text, 0, 3, "#ffffff", 55, 0, transition_in="zoom", width=500, stroke_width=4))

    # ==========================
    # Scene 2: Detail (3-6s)
    # ==========================
    detail_img_idx = random_gen.randint(1, 4)
    image_clips.append(_create_image_clip(images[detail_img_idx]["storage_url"], 3, 3.01, "slideRight", "zoom", 0.05, 0))
    
    detail_types = []
    if "bts" in area.lower() or "mrt" in area.lower() or "รถไฟฟ้า" in area:
        detail_types.append(f"📌 {condo_name}\nใกล้รถไฟฟ้า")
    if "สัตว์" in area or "pet" in area.lower():
        detail_types.append(f"🐾 {condo_name}\nเลี้ยงสัตว์ได้")
    if price and price not in ("Unknown", "null", "ไม่ระบุ"):
        detail_types.append(f"💰 {condo_name}\n{price}")
    
    if detail_types:
        detail_text = random_gen.choice(detail_types)
    else:
        detail_text = f"📌 {condo_name}\n{area[:20]}"
        
    text_clips.append(_create_text_clip(detail_text, 3, 3, "#ffffff", 45, -0.1, 0, "fade", width=450, stroke_width=4))

    # ==========================
    # Scene 3-7: Image 1-5 (6-21s)
    # ==========================
    for i in range(5):
        start = 6 + (i * 3)
        img_src = images[i]["storage_url"]
        ai_label = images[i]["ai_label"]
        
        # slight variations in animation
        eff = ["slideUp", "slideDown", "slideLeft", "slideRight", "zoomIn"][i % 5]
        
        image_clips.append(_create_image_clip(img_src, start, 3.01, eff, "fade", 0, 0, scale=1.05))
        
        # Text on images using ai_label
        text_clips.append(_create_text_clip(f"✅ {ai_label}", start, 3, "#ffffff", 45, 0.3, 0, transition_in="fade", width=400, stroke_width=4))

    # ==========================
    # Scene 8: CTA (21-24s)
    # ==========================
    image_clips.append(_create_image_clip(images[1]["storage_url"], 21, 3.01, "zoomIn", "slideDown", 0, 0))
    
    cta_lines = ["สนใจติดต่อ"]
    if contact_phone and contact_phone not in ("Unknown", "null", "ไม่ระบุ"):
        cta_lines.append(f"โทร: {contact_phone}")
    if contact_line and contact_line not in ("Unknown", "null", "ไม่ระบุ"):
        cta_lines.append(f"Line: {contact_line}")
        
    cta_text = "\n".join(cta_lines)

    if cta_template_id == 1:
        text_clips.append(_create_text_clip(cta_text, 21, 3, "#000000", 35, 0, has_bg=True, width=450, height=200))
    elif cta_template_id == 2:
        text_clips.append(_create_text_clip(cta_text, 21, 3, "#fff700", 40, -0.2, stroke_width=6, width=450))
    elif cta_template_id == 3:
        text_clips.append(_create_text_clip(cta_text, 21, 3, "#ffffff", 35, 0.2, has_bg=True, width=500, height=180))
    else: # 4
        text_clips.append(_create_text_clip(cta_text, 21, 3, "#ff5555", 45, 0, stroke_width=5, width=450))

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

def build_shotstack_json_v2(listing: Dict[str, Any], image_urls: List[str],user: Dict[str, Any]) -> Dict[str, Any]:
    text_clips = []
    image_clips = []
    tracks = []

    start = 0
    startText = 0

    # add text hook
    tracks.append(_create_clip(_create_hook_text_clip(listing.get("hook"))))
    startText += 3.2
    # add image hook
    image_clips.append(_create_scene_clip(image_urls[-1]["storage_url"], start, 3))
    start += 3

    for item in image_urls:
         # add text hook
        tracks.append(_create_clip(_create_label_text_clip(item.get("ai_label", ""), startText, 3)))
        startText += 3
        # add image between
        image_clips.append(_create_scene_clip(item.get("storage_url", ""), start, 3))
        start += 3

    # add image cta
    image_clips.append(_create_scene_clip(image_urls[0]["storage_url"], start, 3.2))
    # add text cta
    tracks.append(_create_clip(_create_cta_text_clip(user.get("phone_no"),user.get("line_address"), startText, 3)))
    
    tracks.append(_create_clip(image_clips))
    
    payload = {
        "timeline": {
            "fonts": [
                {
                    "src": "https://shotstack-ingest-api-v1-sources.s3.ap-southeast-2.amazonaws.com/qtqut75sbj/zzz01kmb-6zhbe-kb1s7-tqs6w-mxga3t/source.ttf"
                }
            ],
            "background": "#F8F8F8",
            "tracks": tracks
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

def _create_clip(clips: Any) -> Dict[str, Any]:
    # If a single dictionary is passed instead of a list, wrap it in a list []
    if isinstance(clips, dict):
        clips = [clips]
    
    track: Dict[str, Any] = {
        "clips": clips
    }
    return track


def _create_text_with_icon(text: str,type: str) -> str:
    if type == "bts":
        return f"📌 {text}"
    elif type == "pet":
        return f"🐾 {text}"
    elif type == "price":
        return f"💰 {text}"
    elif type == "have":
        return f"✅ {text}"
    elif type == "learn":
        return f"🎓 {text}"
    else:
        return text

def _create_hook_text_clip(text: str) -> Dict[str, Any]: 
    clip: Dict[str, Any] = {
        "asset": {
            "type": "text",
            "text": text,
            "alignment": {
                "horizontal": "center",
                "vertical": "center"
            },
            "font": {
                "color": "#ffffff",
                "family": "Itim",
                "size": 44,
                "lineHeight": 1
            },
            "width": 336,
            "height": 0,
            "stroke": {
                "color": "#000000",
                "width": 4
              }
        },
        "start": 0,
        "length": 3.5,
        "offset": {
            "x": 0,
            "y":0.35
        },
        "position": "center",
        "transition": {
            "in": "zoom"
        }
    }
    
    return clip

def _create_sub_hook_text_clip(text: str) -> Dict[str, Any]: 
    clip: Dict[str, Any] = {
        "asset": {
            "type": "text",
            "text": text,
            "alignment": {
                "horizontal": "center",
                "vertical": "center"
            },
            "font": {
                "color": "#fff700",
                "family": "Itim",
                "size": 36,
                "lineHeight": 1
            },
            "width": 336,
            "height": 0,
            "stroke": {
                "color": "#000000",
                "width": 4
              }
        },
        "start": 0,
        "length": 3.5,
        "offset": {
            "x": 0,
            "y": 0.28
        },
        "position": "center",
        "transition": {
            "in": "zoom"
        }
    }
    
    return clip

def _create_label_text_clip(text: str,start: float, length: float) -> Dict[str, Any]: 
    clip: Dict[str, Any] = {
        "asset": {
            "type": "text",
            "text": text,
            "alignment": {
                "horizontal": "center",
                "vertical": "center"
            },
            "font": {
                "color": "#ffffff",
                "family": "Itim",
                "size": 36,
                "lineHeight": 1
            },
            "width": 336,
            "height": 0,
            "stroke": {
                "color": "#000000",
                "width": 4
              }
        },
        "start": start,
        "length": length,
        "offset": {
            "x": 0,
            "y": 0.12
        },
        "position": "center"
    }
    
    return clip

def _create_sub_label_text_clip(text: str,start: float, length: float) -> Dict[str, Any]: 
    clip: Dict[str, Any] = {
        "asset": {
            "type": "text",
            "text": text,
            "alignment": {
                "horizontal": "center",
                "vertical": "center"
            },
            "font": {
                "color": "#ffffff",
                "family": "Itim",
                "size": 36,
                "lineHeight": 1
            },
            "width": 336,
            "height": 0,
            "stroke": {
                "color": "#000000",
                "width": 4
              }
        },
        "start": start,
        "length": length,
        "offset": {
            "x": 0,
            "y": 0.07
        },
        "position": "center"
    }
    
    return clip

def _create_cta_text_clip(tel: str,line: str ,start: float, length: float) -> Dict[str, Any]: 
    text = f"สนใจติดต่อ\nTel: {tel}\nLine: {line}"
    clip: Dict[str, Any] = {
        "asset": {
            "type": "text",
            "text": text,
            "alignment": {
                "horizontal": "center",
                "vertical": "center"
            },
            "font": {
                "color": "#000000",
                "family": "Itim",
                "size": 32,
                "lineHeight": 1
            },
            "width": 400,
            "height": 240,
            "background": {
                "color": "#ffffff",
                "borderRadius": 18,
                "padding": 0
              }
        },
        "start": start,
        "length": length,
        "offset": {
            "x": 0,
            "y": 0.07
        },
        "position": "center"
    }
    
    return clip

def _create_scene_clip(src: str, start: float, length: float) -> Dict[str, Any]:
    clip: Dict[str, Any] = {
        "asset": {
            "type": "image",
            "src": src
        },
        "start": start,
        "length": length,
        "position": "center"
    }
    return clip