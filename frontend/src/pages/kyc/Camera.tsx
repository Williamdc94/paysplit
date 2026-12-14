import { useCallback, useEffect, useRef, useState } from "react";
import { Button } from "../../components/ui";

const MAX_BYTES = 1_500_000; // backend limit
const ACCEPTED = ["image/jpeg", "image/png"];

/**
 * Selfie capture: live webcam in an oval frame, with a photo-upload fallback when there's no camera
 * or permission is refused. Produces a base64 JPEG/PNG data URL. Nothing is stored in the browser.
 */
export function SelfieCapture({ value, onChange, disabled }: { value: string | null; onChange: (dataUrl: string | null) => void; disabled?: boolean }) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const [cameraState, setCameraState] = useState<"idle" | "starting" | "live" | "unavailable">("idle");
  const [error, setError] = useState<string | null>(null);

  const stop = useCallback(() => {
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
  }, []);

  const start = useCallback(async () => {
    setError(null);
    if (!navigator.mediaDevices?.getUserMedia) {
      setCameraState("unavailable");
      return;
    }
    setCameraState("starting");
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "user", width: { ideal: 960 }, height: { ideal: 720 } },
        audio: false,
      });
      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
        await videoRef.current.play().catch(() => undefined);
      }
      setCameraState("live");
    } catch {
      setCameraState("unavailable");
      setError("We couldn't use your camera. Allow camera access in your browser, or upload a clear photo of your face instead.");
    }
  }, []);

  useEffect(() => stop, [stop]);

  const capture = () => {
    const video = videoRef.current;
    if (!video || !video.videoWidth) return;
    const canvas = document.createElement("canvas");
    const scale = Math.min(1, 960 / video.videoWidth);
    canvas.width = Math.round(video.videoWidth * scale);
    canvas.height = Math.round(video.videoHeight * scale);
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.translate(canvas.width, 0); // un-mirror the preview
    ctx.scale(-1, 1);
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    onChange(canvas.toDataURL("image/jpeg", 0.88));
    stop();
    setCameraState("idle");
  };

  const onFile = (file: File | undefined) => {
    setError(null);
    if (!file) return;
    if (!ACCEPTED.includes(file.type)) return setError("Use a JPEG or PNG photo.");
    if (file.size > MAX_BYTES) return setError("That photo is too large. Use one under 1.5 MB.");
    const reader = new FileReader();
    reader.onload = () => onChange(typeof reader.result === "string" ? reader.result : null);
    reader.onerror = () => setError("We couldn't read that file. Try another photo.");
    reader.readAsDataURL(file);
  };

  const retake = () => {
    onChange(null);
    void start();
  };

  return (
    <div>
      <div className="relative flex h-[260px] items-center justify-center overflow-hidden rounded-[16px] bg-gradient-to-b from-slate-100 to-slate-200">
        {value ? (
          <img src={value} alt="Your selfie" className="h-[220px] w-[220px] rounded-full border-4 border-success object-cover" />
        ) : (
          <>
            <video
              ref={videoRef}
              playsInline
              muted
              aria-label="Camera preview"
              className={`h-[220px] w-[220px] -scale-x-100 rounded-full border-4 object-cover ${cameraState === "live" ? "border-success" : "hidden"}`}
            />
            {cameraState !== "live" && (
              <div className="grid h-[220px] w-[220px] place-items-center rounded-full border-4 border-dashed border-slate-300 px-6 text-center text-sm text-muted">
                {cameraState === "starting" ? "Starting camera…" : "Your camera preview appears here"}
              </div>
            )}
          </>
        )}
      </div>
      <p className="mt-2 text-center text-xs font-medium text-ink">
        {value ? "Looks good? Submit it below, or retake." : "Position your face inside the circle, in good light, looking straight ahead."}
      </p>
      {error && (
        <p role="alert" className="mt-2 text-center text-sm text-danger">
          {error}
        </p>
      )}

      <div className="mt-4 flex flex-wrap justify-center gap-2">
        {value ? (
          <Button variant="secondary" onClick={retake} disabled={disabled}>
            Retake
          </Button>
        ) : cameraState === "live" ? (
          <Button onClick={capture} disabled={disabled} className="min-w-40">
            Take shot
          </Button>
        ) : (
          cameraState !== "unavailable" && (
            <Button onClick={start} loading={cameraState === "starting"} disabled={disabled}>
              Turn on camera
            </Button>
          )
        )}
        {!value && (
          <label className="inline-flex h-11 cursor-pointer items-center rounded-[10px] border border-line bg-white px-4 text-sm font-medium hover:bg-page focus-within:ring-2 focus-within:ring-primary">
            Upload a photo instead
            <input type="file" accept="image/jpeg,image/png" capture="user" className="sr-only" disabled={disabled} onChange={(e) => onFile(e.target.files?.[0])} />
          </label>
        )}
      </div>
    </div>
  );
}
