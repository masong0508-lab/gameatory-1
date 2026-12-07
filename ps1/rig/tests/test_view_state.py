"""ROM-free classification guards for near-neutral PS1 city scenes."""
from pathlib import Path
import sys
import unittest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from payback import view_state, rendered_view_state, measures


class ViewStateTests(unittest.TestCase):
    def test_black_and_fade_stay_distinct(self):
        self.assertEqual(view_state(Image.new('RGB', (320, 224), (0, 0, 0))), 'black')
        self.assertEqual(view_state(Image.new('RGB', (320, 224), (255, 255, 255))), 'white')

    def test_flat_gray_menu_is_not_a_city(self):
        im = Image.new('RGB', (320, 224), (105, 105, 105))
        self.assertEqual(view_state(im), 'menu')

    def test_pale_world_with_few_colored_patches_is_a_city(self):
        im = Image.new('RGB', (320, 224), (120, 121, 123))
        im.paste((75, 135, 180), (8, 50, 27, 194))
        lit, white, chroma = measures(im)
        self.assertGreater(lit, 0.9)
        self.assertLess(chroma, 0.105)
        self.assertGreater(chroma, 0.02)
        self.assertEqual(view_state(im), 'menu')  # image alone is ambiguous
        self.assertEqual(view_state(im, renderer_evidence=True), 'city')

    def test_shaded_world_with_mild_chroma_is_a_city(self):
        im = Image.new('RGB', (320, 224), (57, 65, 60))
        im.paste((100, 140, 165), (4, 4, 36, 180))
        self.assertEqual(view_state(im), 'menu')
        self.assertEqual(view_state(im, renderer_evidence=True), 'city')

    def test_saturated_original_city_rule_still_works(self):
        im = Image.new('RGB', (320, 224), (80, 135, 90))
        im.paste((0, 0, 0), (0, 0, 320, 22))
        self.assertEqual(view_state(im), 'city')

    def test_bridge_menu_like_low_chroma_never_looks_like_city_without_renderer(self):
        # The original language-selection bridge backdrop can have c~=0.03.
        # An image-only rule cannot tell it from a pale city; use real
        # sf3_ok/st3_render progress to authorize the weaker pixel threshold.
        im = Image.new('RGB', (320, 224), (112, 113, 114))
        im.paste((52, 105, 140), (4, 10, 29, 94))
        lit, white, chroma = measures(im)
        self.assertGreater(lit, 0.9)
        self.assertLess(chroma, 0.105)
        self.assertGreater(chroma, 0.02)
        self.assertEqual(view_state(im), 'menu')

        class G:
            def __init__(self, ok, render):
                self.values = {'sf3_ok': ok, 'st3_render': render}
            def v(self, key):
                return self.values.get(key)

        self.assertEqual(rendered_view_state(G(0, 110), im, 100), 'menu')
        self.assertEqual(rendered_view_state(G(1, 100), im, 100), 'menu')
        self.assertEqual(rendered_view_state(G(1, None), im, 100), 'menu')
        # A frame proven by the emulator renderer is allowed the pale path.
        self.assertEqual(rendered_view_state(G(1, 110), im, 100), 'city')
        # The caller's own evidence (Scan on a merged build) decides when given.
        self.assertEqual(rendered_view_state(G(None, None), im, evidence=True), 'city')
        self.assertEqual(rendered_view_state(G(1, 110), im, 100, evidence=False), 'menu')

    def test_scan_on_a_merged_build_uses_page_flips_with_the_clock_running(self):
        """Merged Star-FlyBack has no st3_render: a pale grey street is the city while pages flip and the level clock runs,
        and a pale frame with the clock stopped (a pause menu) is not."""
        from payback import Scan
        pale = Image.new('RGB', (320, 224), (112, 113, 114))
        pale.paste((52, 105, 140), (4, 10, 29, 94))

        class G:
            def __init__(self):
                self.flips, self.clock, self.nrun = 0, 100, 0
                self.flipping, self.ticking = True, True
            def v(self, key):
                return self.flips if key == 'nat_flips' else None
            def level_clock(self):
                return self.clock
            def run(self, k, buttons=()):
                self.nrun += k
                self.flips += k // 4 if self.flipping else 0
                self.clock += k // 2 if self.ticking else 0
            def image(self):
                return pale

        g = G()
        sc = Scan(g, step=60)
        sc.run(600)
        self.assertEqual(sc.states, {'city': 10})
        g.ticking = False
        sc.run(120)
        self.assertEqual(sc.states, {'city': 10, 'menu': 2})

    def test_dark_menu_with_colored_accent_stays_dark(self):
        im = Image.new('RGB', (320, 224), (10, 10, 10))
        im.paste((90, 140, 160), (0, 0, 40, 224))
        self.assertEqual(view_state(im), 'dark')


if __name__ == '__main__':
    unittest.main()
