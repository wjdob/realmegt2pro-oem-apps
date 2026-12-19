import android.app.AlertDialog;
import android.content.Intent;
import android.hardware.camera2.CameraCaptureSession;
import android.hardware.camera2.CameraCaptureSession.StateCallback;
import android.hardware.camera2.CameraDevice;
import android.hardware.camera2.params.InputConfiguration;
import android.os.Build;
import android.os.Handler;
import android.view.Surface;
import com.oplus.camera.Camera;
import java.util.Map;
import realme.camera.compat.PhotoReturn;

/** Test the actual helper against a deterministic host event queue. */
public final class PhotoReturnTest extends StateCallback {
    final CameraCaptureSession session = new CameraCaptureSession();
    final CameraDevice device = new CameraDevice();
    final InputConfiguration input = new InputConfiguration();
    final Surface surface = new Surface();
    final Camera a = new Camera();
    final Object watcher = new Object();
    final StringBuilder events = new StringBuilder();
    boolean throwing;
    boolean changeOnFail;

    StateCallback night() { return PhotoReturn.forRequest(this, device, 0x8019, input); }
    void event(CameraCaptureSession s, String name) {
        assert s == session;
        events.append(name);
    }
    public void onReady(CameraCaptureSession s) { event(s, "R"); }
    public void onConfigured(CameraCaptureSession s) { event(s, "C"); }
    public void onConfigureFailed(CameraCaptureSession s) {
        event(s, "F");
        if (throwing) throw new IllegalStateException("delegate");
        if (changeOnFail) PhotoReturn.forRequest(this, device, 0x8001, null);
    }
    public void onActive(CameraCaptureSession s) { event(s, "A"); }
    public void onClosed(CameraCaptureSession s) { event(s, "X"); }
    public void onCaptureQueueEmpty(CameraCaptureSession s) { event(s, "Q"); }
    public void onSurfacePrepared(CameraCaptureSession s, Surface f) {
        event(s, "S"); assert f == surface;
    }
    void quiet() {
        Handler.drain();
        assert AlertDialog.top == null;
        assert a.launches.isEmpty();
    }
    void blocked() {
        int offers = AlertDialog.offers;
        night().onConfigureFailed(session);
        quiet();
        assert AlertDialog.offers == offers;
    }
    AlertDialog prompt() {
        StateCallback callback = night();
        int count = AlertDialog.offers;
        callback.onConfigureFailed(session);
        callback.onConfigureFailed(session);
        assert AlertDialog.offers == count;
        Handler.drain();
        assert AlertDialog.offers == count + 1;
        assert AlertDialog.top != null;
        assert a.launches.isEmpty();
        return AlertDialog.top;
    }
    void run() {
        assert night() == this;
        Build.VERSION.SDK_INT = 36;
        PhotoReturn.attach(watcher, a);
        assert a.life == null;
        Build.VERSION.SDK_INT = 37;
        PhotoReturn.attach(watcher, new android.app.Activity());
        assert night() == this;
        a.pkg = "other.app";
        PhotoReturn.attach(watcher, a);
        assert a.life == null;
        a.pkg = "com.oplus.camera";
        PhotoReturn.attach(watcher, a);
        PhotoReturn.attach(watcher, a);
        assert a.life != null;
        assert PhotoReturn.forRequest(this, device, 0x8001, input) == this;
        assert PhotoReturn.forRequest(this, device, 0x8019, null) == this;
        assert PhotoReturn.forRequest(this, null, 0x8019, input) == this;
        assert PhotoReturn.forRequest(null, device, 0x8019, input) == null;
        device.id = "0"; assert night() == this;
        device.id = "1";
        StateCallback success = night();
        assert success != this;
        success.onConfigured(session);
        success.onReady(session);
        success.onActive(session);
        success.onCaptureQueueEmpty(session);
        success.onSurfacePrepared(session, surface);
        success.onClosed(session);
        success.onConfigureFailed(session);
        assert "CRAQSXF".contentEquals(events);
        quiet();
        throwing = true;
        try {
            night().onConfigureFailed(session);
            throw new AssertionError("lost delegate exception");
        } catch (IllegalStateException expected) { assert expected.getMessage().equals("delegate"); }
        throwing = false;
        quiet();
        changeOnFail = true;
        blocked();
        changeOnFail = false;
        StateCallback stale = night();
        night();
        stale.onConfigureFailed(session);
        quiet();
        night().onConfigureFailed(session);
        PhotoReturn.forRequest(this, device, 0x8001, null);
        quiet();
        night().onConfigureFailed(session);
        a.life.onActivityPrePaused(a);
        assert night() == this;
        a.life.onActivityResumed(a);
        quiet();
        night().onConfigureFailed(session);
        PhotoReturn.detach(watcher);
        assert a.life == null;
        PhotoReturn.attach(watcher, a);
        quiet();
        a.finishing = true; blocked(); a.finishing = false;
        a.destroyed = true; blocked(); a.destroyed = false;
        a.multi = true; blocked(); a.multi = false;
        a.pip = true; blocked(); a.pip = false;
        a.power.on = false; blocked(); a.power.on = true;
        a.guard.locked = true; blocked(); a.guard.locked = false;
        a.guard.keyguard = true; blocked(); a.guard.keyguard = false;
        a.window.visible = false; blocked(); a.window.visible = true;
        a.window.attached = false; blocked(); a.window.attached = true;
        a.window.focused = false; blocked(); a.window.focused = true;
        a.caller = new Object(); blocked(); a.caller = null;
        a.original.launcher = false; blocked(); a.original.launcher = true;
        a.original.data = new Object(); blocked(); a.original.data = null;
        a.original.clip = new Object(); blocked(); a.original.clip = null;
        a.original.action = "android.media.action.STILL_IMAGE_CAMERA_SECURE"; blocked();
        a.original.action = "android.media.action.IMAGE_CAPTURE"; blocked();
        a.original.action = Intent.ACTION_MAIN;
        AlertDialog.badToken = true; blocked(); AlertDialog.badToken = false;
        prompt().dismiss(); quiet();
        AlertDialog old = prompt();
        night();
        old.click(); quiet();
        old = prompt();
        a.life.onActivityPaused(a);
        old.click(); quiet();
        a.life.onActivityResumed(a);
        old = prompt();
        a.guard.locked = true;
        old.click(); quiet();
        a.guard.locked = false;
        old = prompt();
        old.getWindow().focused = false;
        old.click(); quiet();
        old = prompt();
        a.refuse = true;
        old.click(); quiet();
        a.refuse = false;
        old = prompt();
        PhotoReturn.detach(new Object());
        PhotoReturn.attach(watcher, a);
        old.click();
        old.click();
        Handler.drain();
        assert a.launches.size() == 1;
        Intent photo = a.launches.get(0);
        assert photo.action.equals("android.media.action.STILL_IMAGE_CAMERA");
        assert photo.pkg.equals("com.oplus.camera");
        assert photo.cls.equals("com.oplus.camera.Camera");
        assert photo.extras.equals(Map.of("mode", 0, "android.intent.extras.CAMERA_FACING", 0));
        assert photo.data == null && photo.clip == null;
        a.life.onActivityDestroyed(a);
        assert a.life == null && night() == this;
    }
    public static void main(String[] args) { new PhotoReturnTest().run(); }
}
