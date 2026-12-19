"""Host tests with fake activity, main queue and camera callbacks. No device."""
from pathlib import Path
import subprocess
import tempfile
import unittest

import prepare_photo_return37 as recipe

STUBS = {
    'android.R': 'public class R { public static class string { public static int cancel=0; }}',
    'android.os.Bundle': 'public class Bundle {}',
    'android.os.Looper': 'public class Looper {public static Looper getMainLooper(){return null;}}',
    'android.os.PowerManager': 'public class PowerManager {public boolean on=true; public boolean isInteractive(){return on;}}',
    'android.os.Build': 'public class Build { public static class VERSION { public static int SDK_INT=37; }}',
    'android.os.Handler': '''
public class Handler {
    public Handler(Looper l) {}
    static java.util.Queue<Runnable> queue = new java.util.ArrayDeque<>();
    public boolean post(Runnable r){return queue.offer(r);}
    public static void drain(){while(!queue.isEmpty())queue.remove().run();}
}''',
    'android.app.KeyguardManager': '''
public class KeyguardManager {
    public boolean locked, keyguard;
    public boolean isDeviceLocked(){return locked;}
    public boolean isKeyguardLocked(){return keyguard;}
}''',
    'android.app.Application': '''
import android.os.Bundle;
public class Application {
    public interface ActivityLifecycleCallbacks {
        void onActivityPrePaused(Activity a);
        void onActivityPaused(Activity a);
        void onActivityResumed(Activity a);
        void onActivityDestroyed(Activity a);
        void onActivityCreated(Activity a, Bundle b);
        void onActivityStarted(Activity a);
        void onActivityStopped(Activity a);
        void onActivitySaveInstanceState(Activity a, Bundle b);
    }
}''',
    'android.view.Window': '''
public class Window {
    public boolean attached=true, visible=true, focused=true;
    public Window getDecorView(){return this;}
    public boolean isAttachedToWindow(){return attached;}
    public boolean isShown(){return visible;}
    public boolean hasWindowFocus(){return focused;}
}''',
    'android.view.WindowManager': '''
public class WindowManager {public static class BadTokenException extends RuntimeException {}}''',
    'android.view.Surface': 'public class Surface {}',
    'android.hardware.camera2.params.InputConfiguration': 'public class InputConfiguration {}',
    'android.hardware.camera2.CameraDevice': '''
public class CameraDevice { public String id="1"; public String getId(){return id;} }''',
    'android.hardware.camera2.CameraCaptureSession': '''
import android.view.Surface;
public class CameraCaptureSession {
    public static abstract class StateCallback {
        public abstract void onConfigured(CameraCaptureSession s);
        public abstract void onConfigureFailed(CameraCaptureSession s);
        public abstract void onReady(CameraCaptureSession s);
        public abstract void onActive(CameraCaptureSession s);
        public abstract void onClosed(CameraCaptureSession s);
        public abstract void onCaptureQueueEmpty(CameraCaptureSession s);
        public abstract void onSurfacePrepared(CameraCaptureSession s, Surface surface);
    }
}''',
    'android.content.ActivityNotFoundException': 'public class ActivityNotFoundException extends RuntimeException {}',
    'android.content.Intent': '''
public class Intent {
    public static final String ACTION_MAIN="android.intent.action.MAIN", CATEGORY_LAUNCHER="launcher";
    public String action, pkg, cls;
    public Object data, clip;
    public boolean launcher=true;
    public java.util.Map<String,Integer> extras=new java.util.HashMap<>();
    public Intent(String action){this.action=action;}
    public Intent setClassName(String p, String c){pkg=p;cls=c;return this;}
    public Intent putExtra(String name,int value){extras.put(name,value);return this;}
    public String getAction(){return action;}
    public boolean hasCategory(String c){return launcher && CATEGORY_LAUNCHER.equals(c);}
    public Object getData(){return data;}
    public Object getClipData(){return clip;}
}''',
    'android.provider.MediaStore': '''
public class MediaStore {public static final String INTENT_ACTION_STILL_IMAGE_CAMERA="android.media.action.STILL_IMAGE_CAMERA";}''',
    'android.app.Activity': '''
import android.view.Window;
import android.os.PowerManager;
import android.content.Intent;
public class Activity {
    public final Window window=new Window();
    public final PowerManager power=new PowerManager();
    public final KeyguardManager guard=new KeyguardManager();
    public boolean destroyed, finishing, multi, pip, refuse;
    public Object caller;
    public Application.ActivityLifecycleCallbacks life;
    public String pkg="com.oplus.camera";
    public Intent original=new Intent(Intent.ACTION_MAIN);
    public java.util.List<Intent> launches=new java.util.ArrayList<>();
    public String getPackageName(){return pkg;}
    public Object getCallingActivity(){return caller;}
    public Window getWindow(){return window;}
    public boolean isDestroyed(){return destroyed;}
    public boolean isFinishing(){return finishing;}
    public boolean isInMultiWindowMode(){return multi;}
    public boolean isInPictureInPictureMode(){return pip;}
    public Intent getIntent(){return original;}
    public void startActivity(Intent i){if(refuse)throw new SecurityException();launches.add(i);}
    public void registerActivityLifecycleCallbacks(Application.ActivityLifecycleCallbacks l){
        if(life!=null)throw new AssertionError();life=l;
    }
    public void unregisterActivityLifecycleCallbacks(Application.ActivityLifecycleCallbacks l){
        if(life==l)life=null;
    }
    public <T> T getSystemService(Class<T> type){
        return type.cast(type.equals(KeyguardManager.class) ? guard : power);
    }
}''',
    'com.oplus.camera.Camera': 'public class Camera extends android.app.Activity {}',
    'android.content.DialogInterface': '''
public interface DialogInterface {
    interface OnClickListener {void onClick(DialogInterface d, int n);}
    interface OnDismissListener {void onDismiss(DialogInterface d);}
}''',
    'android.app.AlertDialog': '''
import android.view.Window;
import android.content.DialogInterface;
public class AlertDialog implements DialogInterface {
    public static AlertDialog top;
    public static int offers;
    public static boolean badToken;
    public static class Builder {
        AlertDialog dialog=new AlertDialog();
        public Builder(Activity a) {}
        public Builder setMessage(String text){return this;}
        public Builder setNegativeButton(int label, OnClickListener action){
            if(action!=null)throw new AssertionError(); return this;
        }
        public Builder setPositiveButton(String label, OnClickListener action){dialog.action=action;return this;}
        public AlertDialog create(){return dialog;}
    }
    Window window=new Window();
    OnClickListener action;
    OnDismissListener close;
    public void setOnDismissListener(OnDismissListener l){close=l;}
    public void show(){
        if(badToken)throw new android.view.WindowManager.BadTokenException();
        if(top!=null)throw new AssertionError();top=this;offers++;
    }
    public void dismiss(){if(top==this)top=null;close.onDismiss(this);}
    public Window getWindow(){return window;}
    public boolean isShowing(){return top==this;}
    public void click(){action.onClick(this,1);dismiss();}
}''',
}


class ManualReturnTest(unittest.TestCase):
    def test_android_contract(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            for name, body in STUBS.items():
                path = root / (name.replace('.', '/') + '.java')
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text('package ' + name.rpartition('.')[0] + ';\n' + body)
            java = Path(__file__).with_name('java') / 'PhotoReturnTest.java'
            subprocess.run(['javac', '--release', '17', '-d', root, java,
                            recipe.ROOT / 'front_night37/PhotoReturn.java',
                            *sorted(root.rglob('*.java'))], check=True, timeout=60)
            subprocess.run(['java', '-ea', '-cp', root, 'PhotoReturnTest'], check=True, timeout=60)

    def test_unreviewed_hooks(self):
        for target in (recipe.CAM, recipe.WINDOW, 'Lother;'):
            with self.assertRaises(ValueError):
                recipe.inject('unexpected', target)

    def test_no_duplicate_hook(self):
        call = f"    invoke-direct {{p0, v0}}, {recipe.WINDOW}->bindLens(Landroid/app/Activity;)V\n"
        with self.assertRaises(ValueError):
            recipe.inject('.method public bind()V\n' + call * 2 +
                          '.end method\n.method public close()V\n    return-void\n.end method\n', recipe.WINDOW)
