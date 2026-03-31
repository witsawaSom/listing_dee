"""
Converts the GPT storyboard JSON into a Shotstack API compatible JSON payload.
"""

from typing import Any, Dict, List
import random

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