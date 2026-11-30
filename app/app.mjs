import { matchFace, distance } from './matcher.mjs';

const $ = id => document.getElementById(id);
let db, people = [], samples = [], stream, ready = false, busy = false, sourceReady = false;
const CAMERA_ASPECT_RATIO = 16 / 9;
let sourceKind = null;
let editingId = null;
let guideTimer;
let guideGeneration = 0;

function normalizeName(value) {
  return value.trim().replace(/\s+/g, ' ');
}

function searchKey(value) {
  return normalizeName(value).toLocaleLowerCase('pt-BR').normalize('NFD').replace(/\p{M}/gu, '');
}
const notice = (message, error = false) => { $('notice').textContent = message; $('notice').classList.toggle('error', error); };
function controls() {
  $('camera').disabled = !ready || busy;
  $('file').disabled = !ready || busy;
  $('recognize').disabled = !ready || busy || !sourceReady;
  $('add').disabled = !ready || busy || !sourceReady || samples.length >= 3;
  $('save').disabled = !db || busy || samples.length !== 3;
  $('cancel').disabled = busy;
  $('stop').disabled = busy;
  $('name').disabled = busy;
  document.querySelectorAll('#people button, #thumbnails button').forEach(button => { button.disabled = busy; });
}
async function run(task, available = ready) {
  if (busy || !available) return;
  busy = true; controls();
  try { await task(); } catch (error) { notice(error.message || 'Não foi possível concluir a operação.', true); }
  finally { busy = false; controls(); }
}
function openDatabase() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open('rosto-local', 1);
    request.onupgradeneeded = () => request.result.createObjectStore('people', {keyPath: 'id'});
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(new Error('O armazenamento local está indisponível. Use um navegador com IndexedDB habilitado.'));
  });
}
function storage(action, value) {
  return new Promise((resolve, reject) => {
    const tx = db.transaction('people', action === 'getAll' ? 'readonly' : 'readwrite');
    const request = tx.objectStore('people')[action](...(value === undefined ? [] : [value]));
    tx.oncomplete = () => resolve(request.result);
    tx.onabort = tx.onerror = () => reject(new Error('Não foi possível acessar os cadastros. Verifique o espaço disponível e as permissões do navegador.'));
  });
}
function resetForm(person = null) {
  editingId = person?.id ?? null;
  samples = person ? [...person.samples] : [];
  $('name').value = person?.name ?? '';
  $('register-heading').textContent = person ? 'Editar cadastro' : 'Como você se chama?';
  $('save').textContent = person ? 'Salvar alterações' : 'Salvar cadastro';
  $('cancel').textContent = person ? 'Cancelar edição' : 'Limpar cadastro em andamento';
  renderSamples();
  controls();
}

function focusForm() {
  $('name').focus();
  $('register').scrollIntoView({behavior: 'smooth', block: 'center'});
}

function renderPeople() {
  const query = searchKey($('people-search').value);
  const filtered = people.filter(person => searchKey(person.name).includes(query));
  $('people').replaceChildren();
  $('count').textContent = people.length;
  $('empty').hidden = filtered.length > 0;
  $('empty').textContent = people.length ? 'Nenhum cadastro encontrado.' : 'Seus cadastros aparecerão aqui.';
  for (const person of filtered) {
    const li = document.createElement('li');
    const label = document.createElement('span');
    const actions = document.createElement('div');
    const edit = document.createElement('button');
    const remove = document.createElement('button');
    actions.className = 'person-actions';
    label.textContent = person.name;
    edit.textContent = 'Editar';
    edit.className = 'secondary';
    edit.setAttribute('aria-label', `Editar cadastro de ${person.name}`);
    edit.addEventListener('click', () => {
      if (busy) return;
      if ((editingId || samples.length || $('name').value.trim()) &&
          !confirm('Descartar as alterações do formulário e abrir este cadastro?')) return;
      resetForm(person);
      focusForm();
      notice(`Editando cadastro de ${person.name}.`);
    });
    remove.textContent = 'Excluir';
    remove.setAttribute('aria-label', `Excluir cadastro de ${person.name}`);
    remove.addEventListener('click', () => run(async () => {
      if (!confirm(`Excluir o nome, as imagens e os dados faciais de ${person.name}?`)) return;
      await storage('delete', person.id);
      people = people.filter(item => item.id !== person.id);
      if (editingId === person.id) resetForm();
      renderPeople();
      $('result').hidden = true;
      notice('Cadastro excluído.');
    }, db));
    actions.append(edit, remove);
    li.append(label, actions);
    $('people').append(li);
  }
  controls();
}

function renderSamples() {
  $('samples').textContent = `${samples.length} de 3 imagens adicionadas`;
  const hints = [
    'Primeira foto: olhe de frente para a câmera.',
    'Segunda foto: vire o rosto levemente para um lado.',
    'Terceira foto: vire o rosto levemente para o outro lado.',
    'Confira as fotos e salve. Para trocar uma foto, remova-a e adicione outra.'
  ];
  $('sample-hint').textContent = hints[samples.length];
  $('thumbnails').replaceChildren();
  samples.forEach((sample, index) => {
    const item = document.createElement('div');
    const img = document.createElement('img');
    const remove = document.createElement('button');
    img.src = sample.image;
    img.alt = `Foto ${index + 1} do cadastro`;
    remove.type = 'button';
    remove.className = 'text-button';
    remove.textContent = 'Remover';
    remove.setAttribute('aria-label', `Remover foto ${index + 1}`);
    remove.addEventListener('click', () => {
      samples.splice(index, 1);
      renderSamples();
      controls();
      (ready && sourceReady ? $('add') : $('name')).focus();
    });
    item.append(img, remove);
    $('thumbnails').append(item);
  });
}

function startCameraGuide() {
  const generation = guideGeneration;
  $('camera-guide').hidden = false;
  $('camera-hint').hidden = false;
  $('camera-hint').textContent = 'Centralize o rosto na moldura.';
  async function update() {
    if (generation !== guideGeneration) return;
    try {
      if (!busy && sourceReady) {
        const canvas = snapshot();
        const faces = await faceapi.detectAllFaces(canvas, new faceapi.TinyFaceDetectorOptions({inputSize: 224, scoreThreshold: .6}));
        if (generation !== guideGeneration) return;
        let hint = 'Centralize o rosto na moldura com boa iluminação.';
        if (faces.length > 1) hint = 'Deixe apenas uma pessoa no enquadramento.';
        if (faces.length === 1) {
          const {x, y, width, height} = faces[0].box;
          const centered = Math.abs((x + width / 2) / canvas.width - .5) <= .18 &&
            Math.abs((y + height / 2) / canvas.height - .5) <= .22;
          if (Math.min(width, height) < 80) hint = 'Aproxime o rosto da câmera.';
          else if (centered) hint = 'Rosto centralizado. Você já pode capturar.';
        }
        $('camera-hint').textContent = hint;
      }
    } catch {
      if (generation === guideGeneration) $('camera-hint').textContent = 'Centralize o rosto na moldura.';
    }
    if (generation === guideGeneration) guideTimer = setTimeout(update, 1000);
  }
  guideTimer = setTimeout(update, 1000);
}

function stopCamera() {
  $('viewport').classList.remove('camera-active');
  guideGeneration += 1;
  clearTimeout(guideTimer);
  $('camera-guide').hidden = true;
  $('camera-hint').hidden = true;
  if (stream) stream.getTracks().forEach(track => track.stop());
  stream = undefined; $('video').srcObject = null; $('video').hidden = true; $('stop').hidden = true;
  if (sourceKind === 'camera') { sourceReady = false; sourceKind = null; $('placeholder').hidden = false; $('source').textContent = 'Câmera desligada'; }
}
function snapshot() {
  if (sourceKind === 'camera') return scaledCanvas($('video'), CAMERA_ASPECT_RATIO);
  return scaledCanvas($('preview'));
}

function scaledCanvas(element, aspectRatio) {
  const width = element.videoWidth || element.naturalWidth, height = element.videoHeight || element.naturalHeight;
  if (!width || !height) throw new Error('Aguarde a imagem ficar pronta.');
  const cropWidth = aspectRatio ? Math.min(width, height * aspectRatio) : width;
  const cropHeight = aspectRatio ? Math.min(height, width / aspectRatio) : height;
  const canvas = document.createElement('canvas');
  const scale = Math.min(1, 960 / Math.max(cropWidth, cropHeight));
  canvas.width = Math.round(cropWidth * scale);
  canvas.height = Math.round(cropHeight * scale);
  canvas.getContext('2d').drawImage(
    element, (width - cropWidth) / 2, (height - cropHeight) / 2, cropWidth, cropHeight,
    0, 0, canvas.width, canvas.height
  );
  return canvas;
}
async function analyze(canvas) {
  const detections = await faceapi.detectAllFaces(canvas, new faceapi.TinyFaceDetectorOptions({inputSize: 416, scoreThreshold: .6})).withFaceLandmarks(true).withFaceDescriptors();
  if (detections.length === 0) throw new Error('Nenhum rosto detectado. Melhore a iluminação e aproxime o rosto.');
  if (detections.length !== 1) throw new Error('Há mais de um rosto na imagem. Use uma imagem com apenas uma pessoa.');
  const detection = detections[0];
  if (Math.min(detection.detection.box.width, detection.detection.box.height) < 80) throw new Error('O rosto está muito distante. Aproxime-o e tente novamente.');
  return Array.from(detection.descriptor);
}
export function descriptorFromImage(image) {
  return analyze(scaledCanvas(image));
}

$('camera').addEventListener('click', () => run(async () => {
  if (!navigator.mediaDevices?.getUserMedia) throw new Error('Câmera indisponível. Abra pelo endereço localhost ou HTTPS, ou selecione uma imagem.');
  stopCamera();
  try {
    stream = await navigator.mediaDevices.getUserMedia({
      video: {
        facingMode: 'user',
        width: {ideal: 960},
        height: {ideal: 540},
        aspectRatio: {ideal: CAMERA_ASPECT_RATIO}
      },
      audio: false
    });
    $('video').srcObject = stream;
    await $('video').play();
    sourceKind = 'camera'; sourceReady = true;
    $('viewport').classList.add('camera-active');
    $('video').hidden = false; $('preview').hidden = true; $('placeholder').hidden = true; $('stop').hidden = false;
    $('source').textContent = 'Câmera ativa · uma pessoa por vez'; $('result').hidden = true;
    stream.getVideoTracks()[0].addEventListener('ended', () => { stopCamera(); controls(); });
    startCameraGuide();
    notice('Câmera pronta. Você pode reconhecer ou adicionar uma imagem ao cadastro.');
  } catch (error) { stopCamera(); throw new Error('Não foi possível abrir a câmera. Verifique a permissão e se outro aplicativo está usando a câmera. Você também pode selecionar uma imagem.'); }
}));
$('stop').addEventListener('click', () => { stopCamera(); controls(); });
$('file').addEventListener('change', () => {
  const file = $('file').files[0]; $('file').value = '';
  if (!file) return;
  run(async () => {
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type) || file.size > 10 * 1024 * 1024) throw new Error('Escolha uma imagem JPG, PNG ou WebP de até 10 MB.');
    const url = URL.createObjectURL(file);
    try {
      const image = new Image(); image.src = url; await image.decode();
      stopCamera(); $('preview').src = image.src; await $('preview').decode();
      $('preview').hidden = false; $('placeholder').hidden = true;
      sourceKind = 'image'; sourceReady = true; $('source').textContent = 'Imagem pronta para análise'; $('result').hidden = true;
      notice('Imagem pronta. Reconheça o rosto ou adicione ao cadastro.');
    } finally { URL.revokeObjectURL(url); }
  });
});
$('add').addEventListener('click', () => run(async () => {
  const canvas = snapshot(), descriptor = await analyze(canvas);
  if (samples.some(sample => distance(descriptor, sample.descriptor) < .04)) throw new Error('Esta imagem já foi adicionada ou é muito semelhante. Use outra foto ou mude levemente a posição.');
  if (samples.length && samples.some(sample => distance(descriptor, sample.descriptor) > .6)) throw new Error('As imagens parecem ser de pessoas diferentes. Use somente fotos da mesma pessoa.');
  samples.push({descriptor, image: canvas.toDataURL('image/jpeg', .8)});
  renderSamples(); notice(samples.length === 3 ? 'As 3 imagens estão prontas. Confira o nome e salve o cadastro.' : 'Imagem adicionada. Altere levemente a posição para a próxima foto.');
}));
$('cancel').addEventListener('click', () => resetForm());
$('people-search').addEventListener('input', renderPeople);
$('register').addEventListener('submit', event => {
  event.preventDefault();
  run(async () => {
    const name = normalizeName($('name').value);
    if (!name || name.length > 80 || samples.length !== 3) throw new Error('Informe um nome de até 80 caracteres e adicione 3 imagens.');
    const others = people.filter(person => person.id !== editingId);
    if (others.some(person => person.name.toLocaleLowerCase('pt-BR') === name.toLocaleLowerCase('pt-BR'))) throw new Error('Já existe um cadastro com esse nome. Use um nome que permita distinguir a pessoa.');
    if (samples.some(sample => matchFace(sample.descriptor, others))) throw new Error('Este rosto já corresponde a um cadastro. Confira a lista de pessoas.');
    const person = {id: editingId ?? crypto.randomUUID(), name, samples};
    await storage('put', person);
    people = [...others, person];
    resetForm();
    renderPeople();
    $('result').hidden = true;
    notice(`Cadastro de ${name} salvo com sucesso.`);
  }, db);
});
$('recognize').addEventListener('click', () => run(async () => {
  $('result').hidden = true;
  const descriptor = await analyze(snapshot()), person = matchFace(descriptor, people);
  $('result-text').textContent = person ? `Rosto reconhecido: ${person.name}` : 'Rosto não reconhecido. Deseja fazer um novo cadastro?';
  $('new-person').hidden = Boolean(person); $('result').hidden = false;
  notice(person ? 'Reconhecimento concluído.' : 'Nenhuma correspondência segura encontrada.');
}));
$('new-person').addEventListener('click', () => {
  if (editingId && !confirm('Cancelar a edição para iniciar um novo cadastro?')) return;
  if (editingId) resetForm();
  focusForm();
  notice('Informe o nome e adicione 3 imagens para cadastrar este rosto.');
});
window.addEventListener('pagehide', stopCamera);
async function initialize() {
  try {
    const database = await openDatabase();
    db = database;
    people = await storage('getAll');
    renderPeople();
    await new Promise((resolve, reject) => { const script = document.createElement('script'); script.src = 'vendor/face-api.min.js'; script.onload = resolve; script.onerror = () => reject(new Error('Biblioteca não instalada. Execute python3 scripts/setup.py e recarregue esta página.')); document.head.append(script); });
    await Promise.all([faceapi.nets.tinyFaceDetector.loadFromUri('models'), faceapi.nets.faceLandmark68TinyNet.loadFromUri('models'), faceapi.nets.faceRecognitionNet.loadFromUri('models')]);
    ready = true; notice('Tudo pronto. Ative a câmera ou selecione uma imagem.');
  } catch (error) { notice(`${error.message} Se os modelos não carregaram, execute python3 scripts/setup.py e recarregue.`, true); }
  controls();
}
renderSamples();
initialize();
