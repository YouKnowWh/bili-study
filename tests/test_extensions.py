from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugin"))
import asr
import core


class Extensions(unittest.IsolatedAsyncioTestCase):
    async def test_comments_forward_page_and_order(self):
        video = Mock(get_info=AsyncMock(return_value={"aid": 42}))
        with patch.object(core, "credential", return_value=None), patch.object(core.video, "Video", return_value=video), patch.object(core.comment, "get_comments", new_callable=AsyncMock) as fetch:
            fetch.return_value = {"replies": []}
            for page, order in ((1, "like"), (2, "time")):
                result = await core.comments("BV1Mb411e7re", page=page, order=order)
                self.assertEqual(result["page"], page)
                self.assertEqual(fetch.call_args.kwargs["order"], core.comment.OrderType[order.upper()])
                self.assertEqual(fetch.call_args.kwargs["page_index"], page)

    async def test_comment_thread_uses_root_and_page(self):
        video = Mock(get_info=AsyncMock(return_value={"aid": 42}))
        reply = {"rpid": 123, "member": {"uname": "reader"}, "content": {"message": "reply"}}
        thread = Mock(get_sub_comments=AsyncMock(return_value={"replies": [reply]}))
        with patch.object(core, "credential", return_value=None), patch.object(core.video, "Video", return_value=video), patch.object(core.comment, "Comment", return_value=thread) as ctor:
            result = await core.comments("BV1Mb411e7re", page=2, root_id="100")
        ctor.assert_called_once_with(42, core.comment.CommentResourceType.VIDEO, 100, credential=None)
        thread.get_sub_comments.assert_awaited_once_with(page_index=2, page_size=20)
        self.assertEqual(result["items"][0]["id"], "123")
        self.assertIsNone(result["order"])

    def test_audio_conversion(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "source.wav", Path(tmp) / "audio.wav"
            with wave.open(str(src), "wb") as f:
                f.setparams((2, 2, 44100, 0, "NONE", ""))
                f.writeframes(bytes(44100 * 4))
            asr.convert(src, dst)
            with wave.open(str(dst), "rb") as f:
                self.assertEqual((f.getnchannels(), f.getframerate(), f.getnframes()), (1, 16000, 16000))

    async def test_reject_drm(self):
        with self.assertRaises(core.BiliError):
            await asr.download({"is_drm": True}, None)
