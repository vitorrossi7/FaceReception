let models;

function loadModels() {
  if (!models) {
    models = (async () => {
      await new Promise((resolve, reject) => {
        const script = document.createElement('script');
        script.src = '/facial/vendor/face-api.min.js';
        script.onload = resolve;
        script.onerror = reject;
        document.head.append(script);
      });
      const {nets} = globalThis.faceapi;
      await Promise.all([
        nets.tinyFaceDetector.loadFromUri('/facial/modelos'),
        nets.faceLandmark68TinyNet.loadFromUri('/facial/modelos'),
        nets.faceRecognitionNet.loadFromUri('/facial/modelos')
      ]);
    })().catch(() => {
      models = undefined;
      throw new Error('Modelos faciais indisponíveis. Use o código ou procure a recepção.');
    });
  }
  return models;
}

async function describe(source, width, height, cropWidth = width, cropHeight = height) {
  if (!width || !height) throw new Error('Aguarde a imagem ficar pronta.');
  const scale = Math.min(1, 960 / Math.max(cropWidth, cropHeight));
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(cropWidth * scale);
  canvas.height = Math.round(cropHeight * scale);
  canvas.getContext('2d').drawImage(source, (width - cropWidth) / 2, (height - cropHeight) / 2,
    cropWidth, cropHeight, 0, 0, canvas.width, canvas.height);
  const api = globalThis.faceapi;
  const faces = await api.detectAllFaces(canvas, new api.TinyFaceDetectorOptions({
    inputSize: 416, scoreThreshold: .6
  })).withFaceLandmarks(true).withFaceDescriptors();
  if (!faces.length) throw new Error('Nenhum rosto detectado. Centralize o rosto e melhore a iluminação.');
  if (faces.length > 1) throw new Error('Mais de um rosto detectado. Deixe uma pessoa no enquadramento.');
  const {width: faceWidth, height: faceHeight} = faces[0].detection.box;
  if (Math.min(faceWidth, faceHeight) < 80) throw new Error('Aproxime o rosto ou use uma foto mais próxima.');
  return Array.from(faces[0].descriptor);
}

export async function descriptorFromPhoto(file) {
  if (!file || !['image/jpeg', 'image/png', 'image/webp'].includes(file.type) || file.size > 10 * 1024 * 1024) {
    throw new Error('Escolha uma foto JPG, PNG ou WebP de até 10 MB.');
  }
  await loadModels();
  const url = URL.createObjectURL(file);
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    return await describe(image, image.naturalWidth, image.naturalHeight);
  } finally {
    URL.revokeObjectURL(url);
  }
}

export function camera(parent, onCapture, {automatic = false} = {}) {
  const frame = document.createElement('div');
  frame.className = 'facial-frame';
  const outline = document.createElement('div');
  outline.className = 'facial-outline';
  outline.setAttribute('aria-hidden', 'true');
  outline.hidden = true;
  const video = document.createElement('video');
  video.className = 'facial-preview';
  video.muted = video.playsInline = video.hidden = true;
  const start = document.createElement('button');
  const capture = document.createElement('button');
  const stop = document.createElement('button');
  const status = document.createElement('p');
  status.setAttribute('role', 'status');
  for (const [button, label] of [[start, 'Ativar câmera'], [capture, 'Capturar rosto'], [stop, 'Desligar câmera']]) {
    button.type = 'button';
    button.className = 'secondary';
    button.textContent = label;
  }
  frame.append(video, outline);
  parent.append(frame, start, capture, stop, status);
  const trackingCanvas = document.createElement('canvas');
  trackingCanvas.width = 320;
  trackingCanvas.height = 180;
  const trackingContext = trackingCanvas.getContext('2d');
  let stream;
  let closed = false;
  let timer;
  let scanning = automatic;
  let trackingTimer;
  let tracking;

  async function updateOutline(current) {
    if (!current || stream !== current || closed) return;
    if (!tracking && !capture.disabled && video.readyState >= 2) {
      try {
        const width = Math.min(video.videoWidth, video.videoHeight * 16 / 9);
        const height = Math.min(video.videoHeight, video.videoWidth * 9 / 16);
        trackingContext.drawImage(video, (video.videoWidth - width) / 2, (video.videoHeight - height) / 2,
          width, height, 0, 0, trackingCanvas.width, trackingCanvas.height);
        const api = globalThis.faceapi;
        tracking = api.detectAllFaces(trackingCanvas, new api.TinyFaceDetectorOptions({
          inputSize: 224, scoreThreshold: .6
        }));
        const faces = await tracking;
        if (stream !== current || closed) return;
        outline.hidden = faces.length !== 1;
        if (!outline.hidden) {
          const {x, y, width: faceWidth, height: faceHeight} = faces[0].box;
          outline.style.left = 100 * x / trackingCanvas.width + '%';
          outline.style.top = 100 * y / trackingCanvas.height + '%';
          outline.style.width = 100 * faceWidth / trackingCanvas.width + '%';
          outline.style.height = 100 * faceHeight / trackingCanvas.height + '%';
        }
      } catch {
        if (stream === current) outline.hidden = true;
      } finally {
        tracking = undefined;
      }
    }
    if (stream === current && !closed) trackingTimer = setTimeout(() => updateOutline(current), 120);
  }

  function stopStream() {
    clearTimeout(timer);
    clearTimeout(trackingTimer);
    outline.hidden = true;
    frame.hidden = true;
    stream?.getTracks().forEach(track => track.stop());
    stream = undefined;
    video.srcObject = null;
    video.hidden = capture.hidden = stop.hidden = true;
    start.hidden = false;
  }

  function close() {
    closed = true;
    stopStream();
    window.removeEventListener('pagehide', close);
  }

  window.addEventListener('pagehide', close);
  stopStream();
  stop.onclick = stopStream;
  start.onclick = async () => {
    start.disabled = true;
    status.textContent = '';
    try {
      await loadModels();
      if (closed) return;
      if (!navigator.mediaDevices?.getUserMedia) throw new Error('Câmera indisponível. Use localhost ou HTTPS.');
      const media = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: {facingMode: 'user', width: {ideal: 960}, height: {ideal: 540}, aspectRatio: {ideal: 16 / 9}}
      });
      if (closed) {
        media.getTracks().forEach(track => track.stop());
        return;
      }
      stream = media;
      video.srcObject = stream;
      await video.play();
      if (closed) return;
      frame.hidden = video.hidden = capture.hidden = stop.hidden = false;
      media.getVideoTracks()[0]?.addEventListener('ended', () => {
        if (stream === media) stopStream();
      });
      start.hidden = true;
      status.textContent = 'Centralize o rosto e fique em um local bem iluminado.';
      scanning = automatic;
      updateOutline(media);
      if (scanning) timer = setTimeout(capture.onclick, 650);
    } catch (error) {
      stopStream();
      status.textContent = error.name === 'NotAllowedError'
        ? 'Câmera sem permissão. Use o código ou procure a recepção.'
        : (error.name === 'Error' ? error.message : 'Câmera indisponível. Use o código ou procure a recepção.');
    } finally {
      start.disabled = false;
    }
  };

  capture.onclick = async () => {
    if (capture.disabled || !stream) return;
    clearTimeout(timer);
    capture.disabled = true;
    const current = stream;
    try {
      await tracking?.catch(() => {});
      if (closed || stream !== current) return;
      const width = video.videoWidth;
      const height = video.videoHeight;
      const descriptor = await describe(video, width, height, Math.min(width, height * 16 / 9),
        Math.min(height, width * 9 / 16));
      if (closed || stream !== current) return;
      scanning = false;
      await onCapture(descriptor);
    } catch (error) {
      if (!closed && stream === current) status.textContent = error.message;
    } finally {
      capture.disabled = false;
      if (scanning && !closed && stream === current) timer = setTimeout(capture.onclick, 900);
    }
  };
  if (automatic) start.click();
  return close;
}
