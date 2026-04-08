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

def _create_sfx_clip(src: str, start: float, length: float) -> Dict[str, Any]:
    clip: Dict[str, Any] = {
        "asset": {
            "type": "audio",
            "src": src,
            "volume": 1
        },
        "start": start,
        "length": length,
        "position": "center"
    }
    return clip

def _create_sfx_url(type: str) -> str:
    if type == "wink":
        return "https://shotstack-ingest-api-v1-sources.s3.ap-southeast-2.amazonaws.com/qtqut75sbj/zzz01kng-mh1e0-s2fc8-0mm6y-sczvcp/source.wav"
    elif type == "tear_paper":
        return "https://shotstack-ingest-api-v1-sources.s3.ap-southeast-2.amazonaws.com/qtqut75sbj/zzz01kng-mgp1m-1yt0j-344ac-v4t7bb/source.wav"
    elif type == "pop":
        return "https://shotstack-ingest-api-v1-sources.s3.ap-southeast-2.amazonaws.com/qtqut75sbj/zzz01kng-mevga-m3scn-33a6f-zyb2mt/source.mp3"
    elif type == "digital":
        return "https://shotstack-ingest-api-v1-sources.s3.ap-southeast-2.amazonaws.com/qtqut75sbj/zzz01kng-megp8-5a3d6-wyfd2-yg0jby/source.mp3"
    elif type == "take_photo":
        return "https://shotstack-ingest-api-v1-sources.s3.ap-southeast-2.amazonaws.com/qtqut75sbj/zzz01kng-me4jg-7aanq-0e2h5-angwdb/source.mp3"
    elif type == "huh":
        return "https://shotstack-ingest-api-v1-sources.s3.ap-southeast-2.amazonaws.com/qtqut75sbj/zzz01kng-mdq88-m34kq-k9w65-wdgj3q/source.mp3"
    elif type == "click":
        return "https://shotstack-ingest-api-stage-sources.s3.ap-southeast-2.amazonaws.com/wrswap32ja/zzz01knn-nqqym-qgqgd-9rpsw-1r7nfx/source.mp3"
    elif type == "buh":
        return "https://shotstack-ingest-api-stage-sources.s3.ap-southeast-2.amazonaws.com/wrswap32ja/zzz01knn-nqqym-qgqgd-9rpsw-1r7nfx/source.mp3"
    elif type == "fah":
        return "https://shotstack-ingest-api-stage-sources.s3.ap-southeast-2.amazonaws.com/wrswap32ja/zzz01knn-nqkpz-g0nyt-rvrsn-s8x3jn/source.mp3"
    elif type == "popular_riser":
        return "https://shotstack-ingest-api-stage-sources.s3.ap-southeast-2.amazonaws.com/wrswap32ja/zzz01knn-nqede-rng2w-sdkcr-frv0r4/source.mp3"
    elif type == "swoosh":
        return "https://shotstack-ingest-api-stage-sources.s3.ap-southeast-2.amazonaws.com/wrswap32ja/zzz01knn-nqegh-gzjqn-zdhps-mc50m7/source.mp3"
    elif type == "shocking":
        return "https://shotstack-ingest-api-stage-sources.s3.ap-southeast-2.amazonaws.com/wrswap32ja/zzz01knn-nqem8-m7h44-fffe3-vyvmbt/source.mp3"
    elif type == "woosh":
        return "https://shotstack-ingest-api-stage-sources.s3.ap-southeast-2.amazonaws.com/wrswap32ja/zzz01knn-nqeqc-6z9pc-z92qq-73g5g5/source.mp3"
    elif type == "glitch":
        return "https://shotstack-ingest-api-stage-sources.s3.ap-southeast-2.amazonaws.com/wrswap32ja/zzz01knn-nqf03-m327d-5xtdk-ayqsve/source.mp3"
    elif type == "takingphoto":
        return "https://shotstack-ingest-api-stage-sources.s3.ap-southeast-2.amazonaws.com/wrswap32ja/zzz01knn-nqfht-7vpa0-0kb8g-8ntj65/source.mp3"
    elif type == "magic":
        return "https://shotstack-ingest-api-stage-sources.s3.ap-southeast-2.amazonaws.com/wrswap32ja/zzz01knn-nqfqt-1h8j0-x8s9c-64cpet/source.mp3"
    elif type == "taco-bell-bong-sfx":
        return "https://shotstack-ingest-api-stage-sources.s3.ap-southeast-2.amazonaws.com/wrswap32ja/zzz01knn-nqfs9-kkeys-w4071-pgpkaz/source.mp3"
    elif type == "vine-boom":
        return "https://shotstack-ingest-api-stage-sources.s3.ap-southeast-2.amazonaws.com/wrswap32ja/zzz01knn-nqfte-cyv5t-2pztj-dnjfbk/source.mp3"
    elif type == "pop":
        return "https://shotstack-ingest-api-stage-sources.s3.ap-southeast-2.amazonaws.com/wrswap32ja/zzz01knn-nqfvt-mvbyr-kg0e1-t3xn9t/source.mp3"
    elif type == "tearpaper":
        return "https://shotstack-ingest-api-stage-sources.s3.ap-southeast-2.amazonaws.com/wrswap32ja/zzz01knn-nqfvy-zmztf-xpds0-4w86ae/source.wav"
    elif type == "ding":
        return "https://shotstack-ingest-api-stage-sources.s3.ap-southeast-2.amazonaws.com/wrswap32ja/zzz01knn-nqfzp-8afke-wn8w2-s0jx3d/source.mp3"
    elif type == "releaseshutter":
        return "https://shotstack-ingest-api-stage-sources.s3.ap-southeast-2.amazonaws.com/wrswap32ja/zzz01knn-nqhz8-bk78y-vqsfa-asb0j9/source.wav"
    elif type == "punch":
        return "https://shotstack-ingest-api-stage-sources.s3.ap-southeast-2.amazonaws.com/wrswap32ja/zzz01knn-nqjdp-mgvk6-pw4ye-ndzzwb/source.mp3"
    elif type == "rizz-sound-effect":
        return "https://shotstack-ingest-api-stage-sources.s3.ap-southeast-2.amazonaws.com/wrswap32ja/zzz01knn-nqkeb-jknhc-dcfka-efvyem/source.mp3"
    elif type == "core-sound-effect":
        return "https://shotstack-ingest-api-stage-sources.s3.ap-southeast-2.amazonaws.com/wrswap32ja/zzz01knn-nqkhv-vkntv-j6vgr-68njqb/source.mp3"
    elif type == "cha-ching-money":
        return "https://shotstack-ingest-api-stage-sources.s3.ap-southeast-2.amazonaws.com/wrswap32ja/zzz01knn-nqkkz-9k1v1-mvzjv-5sz4mc/source.mp3"
    else:
        return "https://shotstack-ingest-api-stage-sources.s3.ap-southeast-2.amazonaws.com/wrswap32ja/zzz01knn-nqqym-qgqgd-9rpsw-1r7nfx/source.mp3"
