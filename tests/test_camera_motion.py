import unittest

import z_image_base_pipeline as pipeline


class CameraMotionFilterTests(unittest.TestCase):
    def test_supported_camera_moves_return_zoompan_filters(self):
        motions = (
            "slow_zoom_in", "slow_zoom_out", "pan_left_to_right",
            "pan_right_to_left", "tilt_up", "tilt_down", "subtle_parallax",
        )
        for motion in motions:
            with self.subTest(motion=motion):
                value = pipeline._camera_motion_filter(motion, 5.0)
                self.assertIn("zoompan=", value)
                self.assertIn("s=1620x1080", value)
                self.assertIn("fps=30", value)

    def test_unknown_motion_fails_soft_to_slow_zoom_in(self):
        self.assertEqual(
            pipeline._camera_motion_filter("unrecognized", 5.0),
            pipeline._camera_motion_filter("slow_zoom_in", 5.0),
        )

    def test_frame_travel_is_bounded_by_shot_duration(self):
        short = pipeline._camera_motion_filter("pan_left_to_right", 2.0)
        long = pipeline._camera_motion_filter("pan_left_to_right", 8.0)
        self.assertIn("min(on/60,1)", short)
        self.assertIn("min(on/240,1)", long)


if __name__ == "__main__":
    unittest.main()
