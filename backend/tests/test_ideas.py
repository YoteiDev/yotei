from app.modules.ideas.schemas import IdeaPlatform
from app.modules.ideas.service import detect_platform


def test_detect_youtube():
    assert detect_platform("https://www.youtube.com/watch?v=abc123") == IdeaPlatform.YOUTUBE
    assert detect_platform("https://youtu.be/abc123") == IdeaPlatform.YOUTUBE


def test_detect_instagram():
    assert detect_platform("https://www.instagram.com/reel/xyz/") == IdeaPlatform.INSTAGRAM


def test_detect_tiktok():
    assert detect_platform("https://www.tiktok.com/@user/video/123") == IdeaPlatform.TIKTOK


def test_detect_generic():
    assert detect_platform("https://example.com/blog/post") == IdeaPlatform.GENERIC
