package realme.camera.compat;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Application;
import android.app.KeyguardManager;
import android.content.DialogInterface;
import android.content.Intent;
import android.hardware.camera2.CameraCaptureSession;
import android.hardware.camera2.CameraDevice;
import android.hardware.camera2.params.InputConfiguration;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.provider.MediaStore;
import android.view.Surface;
import android.view.Window;
import java.lang.ref.WeakReference;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicReference;

/**
 * Private Camera alpha7 trial. Offer a manual exit from a rejected front Night
 * session. Never change a configuration, repeat a request or launch on failure.
 */
public final class PhotoReturn extends CameraCaptureSession.StateCallback {
    private static final String PACKAGE = "com.oplus.camera";
    private static final String CAMERA = "com.oplus.camera.Camera";
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    // Camera2Impl shares its original callback. Each configuration gets a fresh
    // identity, even when it doesn't need a wrapper.
    private static final AtomicReference<Object> latest = new AtomicReference<>();
    private static volatile WeakReference<Owner> current = new WeakReference<>(null);

    private final CameraCaptureSession.StateCallback delegate;
    private final WeakReference<Owner> owner;
    private final Object ticket;
    private final AtomicBoolean finished = new AtomicBoolean();

    private PhotoReturn(CameraCaptureSession.StateCallback delegate, Owner owner, Object ticket) {
        this.delegate = delegate;
        this.owner = new WeakReference<>(owner);
        this.ticket = ticket;
    }

    // Both hooks run on the existing WindowWatcher main thread.
    public static void attach(Object watcher, Activity activity) {
        if (Build.VERSION.SDK_INT != 37 || activity == null ||
                !CAMERA.equals(activity.getClass().getName()) ||
                !PACKAGE.equals(activity.getPackageName())) return;
        Owner old = current.get();
        if (old != null && old.watcher.get() == watcher) return;
        if (old != null) old.remove();
        Owner next = new Owner(watcher, activity);
        activity.registerActivityLifecycleCallbacks(next);
        current = new WeakReference<>(next);
    }

    public static void detach(Object watcher) {
        Owner old = current.get();
        if (old != null && old.watcher.get() == watcher) old.remove();
    }

    public static CameraCaptureSession.StateCallback forRequest(
            CameraCaptureSession.StateCallback original, CameraDevice device,
            int mode, InputConfiguration input) {
        Object ticket = new Object();
        latest.set(ticket);
        Owner owner = current.get();
        if (owner == null || owner.paused) return original;
        MAIN.post(new Runnable() {
            @Override public void run() { owner.dismissObsolete(); }
        });
        if (mode != 0x8019 || input == null || original == null || device == null ||
                !"1".equals(device.getId())) return original;
        return new PhotoReturn(original, owner, ticket);
    }

    @Override public void onConfigured(CameraCaptureSession s) {
        finished.set(true);
        delegate.onConfigured(s);
    }
    @Override public void onConfigureFailed(CameraCaptureSession s) {
        delegate.onConfigureFailed(s);
        if (finished.getAndSet(true) || latest.get() != ticket) return;
        Owner target = owner.get();
        if (target != null) MAIN.post(new Runnable() {
            @Override public void run() { target.offer(ticket); }
        });
    }
    @Override public void onReady(CameraCaptureSession s) { delegate.onReady(s); }
    @Override public void onActive(CameraCaptureSession s) { delegate.onActive(s); }
    @Override public void onClosed(CameraCaptureSession s) {
        finished.set(true);
        delegate.onClosed(s);
    }
    @Override public void onCaptureQueueEmpty(CameraCaptureSession s) {
        delegate.onCaptureQueueEmpty(s);
    }
    @Override public void onSurfacePrepared(CameraCaptureSession s, Surface surface) {
        delegate.onSurfacePrepared(s, surface);
    }

    private static final class Owner implements Application.ActivityLifecycleCallbacks {
        final WeakReference<Object> watcher;
        final Activity activity;
        volatile boolean paused;
        AlertDialog prompt;
        Object offered;

        Owner(Object source, Activity activity) {
            watcher = new WeakReference<>(source);
            this.activity = activity;
        }

        boolean eligible(Object ticket, Window window) {
            if (current.get() != this || watcher.get() == null || paused ||
                    latest.get() != ticket || activity.isFinishing() || activity.isDestroyed() ||
                    activity.getCallingActivity() != null || activity.isInMultiWindowMode() ||
                    activity.isInPictureInPictureMode() || window == null ||
                    !window.getDecorView().isAttachedToWindow() ||
                    !window.getDecorView().isShown() ||
                    !window.getDecorView().hasWindowFocus()) return false;
            Intent original = activity.getIntent();
            if (original == null || !Intent.ACTION_MAIN.equals(original.getAction()) ||
                    original.getData() != null || original.getClipData() != null ||
                    !original.hasCategory(Intent.CATEGORY_LAUNCHER)) return false;
            KeyguardManager guard = activity.getSystemService(KeyguardManager.class);
            PowerManager power = activity.getSystemService(PowerManager.class);
            return guard != null && !guard.isDeviceLocked() && !guard.isKeyguardLocked()
                    && power != null && power.isInteractive();
        }

        void offer(Object ticket) {
            if (!eligible(ticket, activity.getWindow()) || prompt != null) return;
            AlertDialog dialog = new AlertDialog.Builder(activity)
                    .setMessage("Front Night preview is unavailable. Open rear Photo?")
                    .setNegativeButton(android.R.string.cancel, null)
                    .setPositiveButton("Open Photo", new DialogInterface.OnClickListener() {
                        @Override public void onClick(DialogInterface shown, int which) {
                            open(shown, ticket);
                        }
                    }).create();
            dialog.setOnDismissListener(new DialogInterface.OnDismissListener() {
                @Override public void onDismiss(DialogInterface d) {
                    if (prompt == d) { prompt = null; offered = null; }
                }
            });
            offered = ticket;
            prompt = dialog;
            try {
                dialog.show();
            } catch (android.view.WindowManager.BadTokenException ignored) {
                prompt = null;
                offered = null;
            }
        }
        void open(DialogInterface shown, Object ticket) {
            AlertDialog active = prompt;
            if (active == null || active != shown || !active.isShowing() ||
                    !eligible(ticket, active.getWindow()) ||
                    !latest.compareAndSet(ticket, null)) return;
            Intent photo = new Intent(MediaStore.INTENT_ACTION_STILL_IMAGE_CAMERA)
                    .setClassName(PACKAGE, CAMERA)
                    .putExtra("mode", 0)
                    .putExtra("android.intent.extras.CAMERA_FACING", 0);
            try {
                activity.startActivity(photo);
            } catch (android.content.ActivityNotFoundException | SecurityException ignored) {
                // Keep the current task. Never fall back to an implicit intent.
            }
        }
        void dismissObsolete() {
            if (prompt != null && latest.get() != offered) {
                AlertDialog old = prompt;
                prompt = null;
                offered = null;
                old.dismiss();
            }
        }
        void pause() {
            paused = true;
            if (current.get() == this) latest.set(null);
            dismissObsolete();
        }
        void remove() {
            pause();
            if (current.get() == this) current.clear();
            activity.unregisterActivityLifecycleCallbacks(this);
        }
        @Override public void onActivityPrePaused(Activity a) { pause(); }
        @Override public void onActivityPaused(Activity a) { pause(); }
        @Override public void onActivityResumed(Activity a) { paused = false; }
        @Override public void onActivityDestroyed(Activity a) { remove(); }
        @Override public void onActivityCreated(Activity a, Bundle b) {}
        @Override public void onActivityStarted(Activity a) {}
        @Override public void onActivityStopped(Activity a) { pause(); }
        @Override public void onActivitySaveInstanceState(Activity a, Bundle b) {}
    }
}
