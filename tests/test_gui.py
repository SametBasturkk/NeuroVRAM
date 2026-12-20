import os
import subprocess
import sys
from pathlib import Path
import unittest
from gui import readable_bytes,App,confirm_manual_key

class GuiTests(unittest.TestCase):
    def test_units(self):
        self.assertEqual(readable_bytes(1024**2),'1.0 MiB')
    def test_manual_key_confirmation(self):
        raw=os.urandom(32)
        with self.assertRaises(ValueError):confirm_manual_key('bad',True,None)
        with self.assertRaises(PermissionError):confirm_manual_key(raw.hex(),False,None)
        key=confirm_manual_key(raw.hex(),True,None)
        self.assertEqual(key.pipe(),raw.hex().encode())
        self.assertIs(confirm_manual_key('',False,key),key)
        self.assertIsNone(confirm_manual_key('',False,None))

    @unittest.skipUnless(os.environ.get('DISPLAY'),'X11 display unavailable')
    def test_desktop_smoke(self):
        # Tcl objects must be collected on their creating thread. Run the
        # actual widget smoke in its own process so later worker tests cannot
        # trigger Tk finalizers off the GUI thread.
        root=Path(__file__).resolve().parents[1]
        code="import sys; sys.path.insert(0,'tests'); from test_gui import GuiTests; GuiTests()._smoke(); import gc; gc.collect()"
        subprocess.run([sys.executable,'-c',code],cwd=root,check=True,timeout=30)

    def _smoke(self):
        app=App()
        try:
            app.update()
            app._set_profile('quality')
            self.assertEqual(app.profile.get(),'quality')
            app._set_profile('maximum');self.assertEqual(app.profile.get(),'maximum')
            self.assertTrue(app.adaptive.get() and app.advanced.get())
            self.assertEqual(app.workers.get(),'0')
            self.assertFalse(app.cooked_bc1.get())
            app._busy(True);self.assertEqual(str(app.start['state']),'disabled')
            app._busy(False);self.assertEqual(str(app.start['state']),'normal')
            self.assertGreater(app.winfo_width(),900)
            app._cooked_settings()
            app.update()
            def widgets(parent):
                for child in parent.winfo_children():
                    yield child
                    yield from widgets(child)
            controls={w.winfo_name():w for w in widgets(app)}
            field=controls['aes']
            confirm=controls['confirm']
            self.assertTrue(bool(field.cget('show')))
            # Keep the button clickable even for invalid or unauthorized
            # input; it must visibly reject, not silently do nothing.
            field.insert(0,'invalid')
            self.assertTrue(confirm.instate(['!disabled']))
            confirm.invoke()
            self.assertTrue(confirm.winfo_exists())
            self.assertIsNone(app.archive_key)
            field.delete(0,'end')
            raw=os.urandom(32)
            field.insert(0,raw.hex())
            confirm.invoke()
            self.assertTrue(confirm.winfo_exists())
            self.assertIsNone(app.archive_key)
            controls['reveal'].invoke()
            self.assertFalse(bool(field.cget('show')))
            controls['reveal'].invoke()
            self.assertTrue(bool(field.cget('show')))
            controls['authorized'].invoke()
            self.assertTrue(confirm.instate(['!disabled']))
            confirm.invoke()
            self.assertFalse(confirm.winfo_exists())
            self.assertIsNotNone(app.archive_key)
            self.assertEqual(app.archive_key.pipe(),raw.hex().encode())
            # Reopen at minimum height: confirmation stays visible.
            app._cooked_settings()
            app.update()
            controls={w.winfo_name():w for w in widgets(app)}
            controls['confirm'].winfo_toplevel().geometry('420x340')
            app.update()
            self.assertTrue(controls['confirm'].winfo_viewable())
            controls['confirm'].invoke()
            self.assertEqual(app.archive_key.pipe(),raw.hex().encode())
        finally:app.destroy()
