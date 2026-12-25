# Arduino defect detection

The inspection program compares a camera capture against the supplied Arduino
reference photos. It aligns the closest-looking reference view to the capture,
then marks sufficiently large image differences on the board.

## Run an inspection

```powershell
python main.py
```

By default, all images in `image/references/` are used. You can provide one
reference image or a different directory with `--ref`:

```powershell
python main.py --ref image\references --cam-index 0
```

At each trigger, align the board with the displayed example and press Space to
capture it. The inspection saves the original capture as `test_N.jpg` and the
annotated result as `result_N.jpg`; red boxes indicate detected differences.
The images in `image/references/` should represent defect-free boards from
different angles. Use consistent camera distance and lighting for reliable
inspection.

## Use the mobile-friendly website

The website lets users capture a board with their device camera or upload a
photo. The server compares each image only with the supplied photos in
`image/references/`; candidate differences and an annotated image are shown in
the browser. Photos are resized for analysis, and uploaded captures and results
are temporary and are not saved.

Run it locally from this directory:

```powershell
python -m pip install -r requirements.txt
python -m uvicorn web_app:app --host 0.0.0.0 --port 8000
```

Open `http://localhost:8000` on the computer. To use a phone on the same
network, open `http://<computer-LAN-address>:8000`. Browsers generally require
HTTPS to grant camera access outside localhost; use the deployed HTTPS URL for
phone camera capture. Photo upload remains available if camera access is not.

### Deploy to Render

Push this project to a GitHub repository, then create a new **Blueprint**
service in Render and select that repository. Render reads `render.yaml`,
installs `requirements.txt`, and starts the web app. The site will be available
at the HTTPS URL provided by Render. Keep the reference photos in the
repository under `image/references/`.
