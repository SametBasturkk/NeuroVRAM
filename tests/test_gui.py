import os
import unittest
from gui import readable_bytes,App

class GuiTests(unittest.TestCase):
    def test_units(self):
        self.assertEqual(readable_bytes(1024**2),'1.0 MiB')
    @unittest.skipUnless(os.environ.get('DISPLAY'),'X11 display unavailable')
    def test_desktop_smoke(self):
        app=App()
        try:
            app.update()
            app._set_profile('quality')
            self.assertEqual(app.profile.get(),'quality')
            app._set_profile('maximum');self.assertEqual(app.profile.get(),'maximum')
            self.assertEqual(app.workers.get(),'0')
            self.assertFalse(app.cooked_bc1.get())
            app._busy(True);self.assertEqual(str(app.start['state']),'disabled')
            app._busy(False);self.assertEqual(str(app.start['state']),'normal')
            self.assertGreater(app.winfo_width(),900)
        finally:app.destroy()
