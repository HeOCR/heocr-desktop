# Desktop model releases

The desktop app checks GitHub’s latest stable desktop release. The launch request already supplies the name, size and SHA-256 of each asset. The app reconstructs the canonical v1 JSON and requires the SHA-256 of the uploaded `heocr-models-v1.json` to match it exactly. This uses GitHub’s HTTPS release metadata as the trust anchor. Anyone able to replace a published release could replace its pins too. Restrict release permissions and enable immutable releases.

## Publishing

The pre-tag Windows verification job runs `python scripts/release_models.py vX.Y.Z release` using the already verified desktop wheel. The same command can prepare a compatible model-only release with a higher stable version. Keep all original assets together. The script checks each model against the engine registry. Verify compatibility, licences, accuracy and provenance before publishing. The protocol covers the four print models, modern and print line readers, handwriting reader, photo detector and page flattener. Changes to the engine, decoding, auxiliary data, preprocessing, licences or tensor signatures need an installer and a new manifest format. Never reuse v1 for those.

## Installing and reverting

About offers Ask first (default), Always download and Off. Turning off the GitHub check stops all model downloads. Only changed weights travel over the network. A new folder is staged, checked byte for byte and renamed, then one atomic settings-file replacement selects the complete snapshot. Existing OCR sessions finish with their starting files. New settings take effect at the next launch. A failed download leaves the prior selection intact. Restore previous models in About to undo an update. The version watermark prevents an immediate repeat download. Old snapshots remain available on disk while another process might still use them. Installing an app at or above the model version returns to the packaged models.
