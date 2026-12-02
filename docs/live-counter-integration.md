# Live counter integration — production preflight

The published README must continue referencing the approved WebP until the replacement passes all gates. The original animation is immutable (SHA-256 2b065fd7aa802b46f9c7ade9d41ac91d45e46276ed27ffd6a80dc794ed243864; 853 frames; 896x181; 34,755 ms; loop 1).

Existing Vercel project developer-os: protected APNG motor, health reports counting=false. It cannot serve the approved WebP unchanged. Do not publish an authentication bypass secret in the README.

Acceptance gates:
1. Inspect approved WebP frames and calibrate the moving numeric field without redrawing characters, name, lamp or counter body.
2. Verify every decoded pixel outside the numeric field, frame count, timing, dimensions and one-shot playback, plus image payload compatibility with GitHub Camo.
3. Reuse persistent Redis counter only after validating admission limits, fail-closed behavior, test namespace isolation and cache behavior. Do not reset the existing production counter.
4. Expose only an intended public image route, not staging authentication credentials. Test the actual public image URL through GitHub before replacing the README source. Keep the static asset as fallback.
5. Be explicit that Camo caching means image-origin requests are not an exact measurement of individual profile visitors.

Run the counter preflight workflow to obtain the frame contact sheet and final frame; it uses no Redis/Vercel secrets and does not mutate the README or animation.
