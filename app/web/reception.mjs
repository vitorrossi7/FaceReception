import {distance, matchFace} from './matcher.mjs';
import {camera, descriptorFromPhoto} from './facial.mjs';

const screen = document.querySelector('#screen');
const navigation = document.querySelector('#navigation');
const feedback = document.querySelector('#feedback');
const SESSION_KEY = 'facereception.session';
let token = location.pathname === '/totem' ? undefined : sessionStorage.getItem(SESSION_KEY);
let user;
let page = 'Painel';
let stopCapture;

function element(tag, text, parent) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  parent?.append(node);
  return node;
}

// Apresentação: modo de layout, rótulos amigáveis e relógio (sem efeito sobre a lógica).
const setMode = mode => { document.body.dataset.mode = mode; };
const LABELS = {
  agendado: 'Agendado', cancelado: 'Cancelado', entrada_registrada: 'Entrada registrada', presente: 'Presente',
  concluida: 'Concluída', aguardando: 'Aguardando', admin: 'Administrador', recepcionista: 'Recepcionista',
  anfitriao: 'Anfitrião', manual: 'Código', facial: 'Facial', facial_simulado: 'Facial (simulado)'
};
const TONES = {
  agendado: 'info', cancelado: 'danger', entrada_registrada: 'success', presente: 'success',
  concluida: 'neutral', aguardando: 'warning'
};
const clock = document.querySelector('#today');
function tick() {
  const now = new Date();
  clock.dateTime = now.toISOString();
  clock.textContent = now.toLocaleDateString('pt-BR', {weekday: 'long', day: 'numeric', month: 'long'}) +
    ' · ' + now.toLocaleTimeString('pt-BR', {hour: '2-digit', minute: '2-digit'});
}
tick();
setInterval(tick, 15000);

function userChip() {
  const chip = document.querySelector('#user-chip');
  chip.replaceChildren();
  chip.hidden = !user;
  if (!user) return;
  const initials = user.nome.split(/\s+/).filter(Boolean).slice(0, 2).map(part => part[0]).join('').toUpperCase();
  element('span', initials, chip).className = 'avatar';
  const text = element('span', undefined, chip);
  text.className = 'user-text';
  element('strong', user.nome, text);
  element('small', LABELS[user.perfil] ?? user.perfil, text);
}

function message(text = '', error = false) {
  feedback.hidden = !text;
  feedback.textContent = text;
  feedback.classList.toggle('error', error);
}

async function api(path, method = 'GET', data, raw = false) {
  const headers = {};
  if (token) headers.Authorization = 'Bearer ' + token;
  if (data && !(data instanceof URLSearchParams)) headers['Content-Type'] = 'application/json';
  const response = await fetch(path, {
    method, headers, body: data instanceof URLSearchParams ? data : data && JSON.stringify(data)
  });
  if (!response.ok) {
    const {detail} = await response.json();
    if (response.status === 401 && token) {
      sessionStorage.removeItem(SESSION_KEY);
      token = user = undefined;
      login();
    }
    throw new Error(typeof detail === 'string' ? detail :
      'Confira os campos informados' + (detail?.[0]?.loc?.[1] ? ' (' + detail[0].loc[1] + ')' : '') + '.');
  }
  if (raw) return response;
  if (response.status !== 204) return response.json();
}

function action(parent, label, callback, primary = false) {
  const button = element('button', label, parent);
  button.type = 'button';
  button.className = primary ? 'primary' : /^(Cancelar|Desativar|Excluir|Descartar|Revogar)/.test(label) ? 'secondary danger' : 'secondary';
  button.addEventListener('click', async () => {
    button.disabled = true;
    message();
    try { await callback(); }
    catch (error) { message(error.message, true); }
    finally { button.disabled = false; }
  });
  return button;
}

function title(text) {
  stopCapture?.();
  stopCapture = undefined;
  screen.replaceChildren();
  element('h1', text, screen).id = 'title';
}

function panel(label) {
  const box = element('article', undefined, screen);
  box.className = 'panel';
  if (label) element('h2', label, box);
  return box;
}

function form(parent, fields, label, submit) {
  const node = element('form', undefined, parent);
  for (const field of fields) {
    const wrapper = element('label', field.label, node);
    const input = element(field.options ? 'select' : 'input', undefined, wrapper);
    input.name = field.name;
    input.required = !field.optional;
    if (field.options) {
      for (const [value, text] of field.options) {
        const option = element('option', text, input);
        option.value = value;
      }
    } else {
      input.type = field.type || 'text';
      if (field.type === 'password') input.autocomplete = 'current-password';
    }
    if (field.value != null) input.value = field.value;
  }
  const button = element('button', label, node);
  button.className = 'primary';
  node.addEventListener('submit', async event => {
    event.preventDefault();
    button.disabled = true;
    message();
    try { await submit(Object.fromEntries(new FormData(node))); }
    catch (error) { message(error.message, true); }
    finally { button.disabled = false; }
  });
}

function table(parent, columns, rows, actions) {
  if (!rows.length) {
    element('p', 'Nenhum registro encontrado.', parent).className = 'empty';
    return;
  }
  const scroll = element('div', undefined, parent);
  scroll.className = 'scroll';
  const grid = element('table', undefined, scroll);
  const head = element('tr', undefined, element('thead', undefined, grid));
  for (const [, label] of columns) element('th', label, head).scope = 'col';
  if (actions) element('th', 'Ações', head).scope = 'col';
  const body = element('tbody', undefined, grid);
  for (const item of rows) {
    const row = element('tr', undefined, body);
    for (const [key] of columns) {
      if (['status', 'perfil', 'metodo_identificacao', 'ativo'].includes(key) && item[key] != null) {
        const cell = element('td', undefined, row);
        const value = key === 'ativo' ? (item[key] ? 'Ativo' : 'Inativo') : LABELS[item[key]] ?? item[key];
        const badge = element('span', value, cell);
        badge.className = 'badge badge-' + (key === 'ativo' ? (item[key] ? 'success' : 'neutral')
          : key === 'status' ? TONES[item[key]] ?? 'neutral' : 'neutral');
        continue;
      }
      element('td', /^(inicio|fim|.*_em)$/.test(key) && item[key]
        ? new Date(item[key]).toLocaleString('pt-BR') : item[key] ?? '—', row);
    }
    if (actions) {
      const actionCell = element('td', undefined, row);
      actionCell.className = 'actions-cell';
      const cell = element('div', undefined, actionCell);
      cell.className = 'row-actions';
      actions(cell, item);
    }
  }
}

const field = (name, label, type = 'text', value, optional = false) => ({name, label, type, value, optional});
const choice = (name, label, options, value, optional = false) => ({name, label, options, value, optional});
const options = items => items.map(item => [item.id, item.nome]);
const operator = () => user.perfil !== 'anfitriao';
const admin = () => user.perfil === 'admin';
const appointmentColumns = [['visitante', 'Visitante'], ['departamento', 'Departamento'], ['anfitriao', 'Anfitrião'], ['inicio', 'Início'], ['fim', 'Fim'], ['status', 'Situação']];
const visitColumns = [['visitante', 'Visitante'], ['departamento', 'Departamento'], ['anfitriao', 'Anfitrião'], ['entrada_em', 'Entrada'], ['saida_em', 'Saída'], ['metodo_identificacao', 'Identificação'], ['status', 'Situação']];
const query = data => new URLSearchParams(Object.entries(data).filter(([, value]) => value !== ''));

function login() {
  navigation.replaceChildren();
  setMode('login');
  userChip();
  title('Entrar na recepção');
  const welcome = panel();
  element('p', 'Informe suas credenciais para acessar o painel da recepção.', welcome).className = 'lead';
  form(welcome, [field('username', 'E-mail ou usuário'), field('password', 'Senha', 'password')], 'Entrar', async data => {
    const result = await api('/auth/token', 'POST', new URLSearchParams({...data, grant_type: 'password'}));
    token = result.access_token;
    sessionStorage.setItem(SESSION_KEY, token);
    user = await api('/auth/me');
    page = 'Painel';
    await render();
  });
}

async function mutate(path, method, data) {
  await api(path, method, data);
  await render();
  message('Alteração registrada.');
}

function nav() {
  navigation.replaceChildren();
  setMode('app');
  userChip();
  const names = ['Painel', 'Agendamentos', 'Histórico'];
  if (operator()) names.splice(1, 0, 'Cadastro');
  if (admin()) names.push('Administração');
  for (const name of names) {
    const button = action(navigation, name, async () => { page = name; await render(); }, page === name);
    button.dataset.page = name;
    if (page === name) button.setAttribute('aria-current', 'page');
  }
  const exit = action(navigation, 'Sair', async () => {
    await api('/auth/logout', 'POST');
    sessionStorage.removeItem(SESSION_KEY);
    token = user = undefined;
    login();
  });
  exit.dataset.page = 'Sair';
}

async function dashboard() {
  const data = await api('/painel');
  const metrics = panel('Movimento de hoje');
  const cards = element('div', undefined, metrics);
  cards.className = 'metrics';
  for (const [key, label] of [['agendamentos', 'Agendamentos esperados'], ['presentes', 'Pessoas presentes'], ['concluidas', 'Visitas concluídas']]) {
    const card = element('div', undefined, cards);
    card.className = 'metric';
    card.dataset.metric = key;
    element('strong', data[key].length, card);
    element('span', label, card);
  }
  const canOperate = operator();
  table(panel('Próximas chegadas'), appointmentColumns, data.agendamentos, canOperate ? (cell, item) => {
    action(cell, 'Registrar entrada', async () => {
      if (confirm('Confirmar entrada de ' + item.visitante + '?')) await mutate('/agendamentos/' + item.id + '/entrada', 'POST');
    });
  } : undefined);
  table(panel('Pessoas presentes'), visitColumns, data.presentes, canOperate ? (cell, item) => {
    action(cell, 'Registrar saída', async () => {
      if (confirm('Confirmar saída de ' + item.visitante + '?')) await mutate('/visitas/' + item.id + '/saida', 'POST');
    });
  } : undefined);
  if (canOperate) {
    action(metrics, 'Cadastrar visitante', async () => { page = 'Cadastro'; await render(); });
    action(metrics, 'Registrar visita avulsa', async () => {
      const box = document.querySelector('#walk-in') ?? await walkInPanel();
      box.scrollIntoView({block: 'nearest'});
      box.querySelector('input').focus({preventScroll: true});
    });
  }
  table(panel('Visitas concluídas hoje'), visitColumns, data.concluidas);
}

async function biometricEditor(item, box, canCapture) {
  stopCapture?.();
  box.hidden = false;
  box.replaceChildren();
  element('h2', 'Biometria de ' + item.nome, box);
  const path = '/visitantes/' + item.id + '/biometria';
  const status = await api(path);
  element('p', status.cadastrada
    ? 'Cadastro ativo até ' + new Date(status.expira_em).toLocaleString('pt-BR') + '.'
    : 'Nenhum cadastro biométrico ativo.', box);
  if (status.cadastrada) action(box, 'Revogar biometria', async () => {
    if (confirm('Excluir o cadastro biométrico deste visitante?')) await mutate(path, 'DELETE');
  });
  if (!canCapture || !item.ativo) return;
  const disclosure = element('label', 'O visitante autorizou o uso biométrico para confirmar chegadas.', box);
  const consent = element('input', undefined, disclosure);
  consent.type = 'checkbox';
  const captureBox = element('div', undefined, box);
  captureBox.hidden = true;
  const samples = [];
  const instructions = element('p', 'Primeira captura: olhe de frente para a câmera.', captureBox);
  const save = action(box, 'Salvar biometria', () => mutate(path, 'PUT', {autorizado: true, amostras: samples}), true);
  save.disabled = true;
  const photoLabel = element('label', 'Foto do visitante (JPG, PNG ou WebP)', box);
  const photo = element('input', undefined, photoLabel);
  photo.type = 'file';
  photo.accept = 'image/jpeg,image/png,image/webp';
  photo.disabled = true;
  const savePhoto = action(box, 'Cadastrar pela foto', async () => {
    const descriptor = await descriptorFromPhoto(photo.files[0]);
    await mutate(path, 'PUT', {autorizado: consent.checked, amostras: [descriptor]});
  }, true);
  savePhoto.disabled = true;
  photo.addEventListener('change', () => { savePhoto.disabled = !consent.checked || !photo.files.length; });
  consent.addEventListener('change', () => {
    stopCapture?.();
    captureBox.querySelector('.facial-frame')?.remove();
    for (const node of captureBox.querySelectorAll('button, p[role=status]')) node.remove();
    samples.length = 0;
    save.disabled = true;
    captureBox.hidden = !consent.checked;
    photo.disabled = !consent.checked;
    if (!consent.checked) photo.value = '';
    savePhoto.disabled = !consent.checked || !photo.files.length;
    instructions.textContent = 'Primeira captura: olhe de frente para a câmera.';
    if (!consent.checked) return;
    stopCapture = camera(captureBox, descriptor => {
      if (samples.some(sample => distance(descriptor, sample) < .04)) {
        throw new Error('Varie levemente a posição do rosto e capture novamente.');
      }
      if (samples.some(sample => distance(descriptor, sample) > .6)) {
        throw new Error('Use somente capturas da mesma pessoa.');
      }
      samples.push(descriptor);
      instructions.textContent = [
        '', 'Segunda captura: vire o rosto levemente para um lado.',
        'Terceira captura: vire levemente para o outro lado.', 'Três capturas prontas para salvar.'
      ][samples.length];
      if (samples.length === 3) {
        stopCapture?.();
        captureBox.querySelector('button').hidden = true;
        save.disabled = false;
      }
    });
  });
  box.scrollIntoView({block: 'nearest'});
}

async function visitors() {
  const {facial_habilitado: canCapture} = await api('/configuracao');
  if (canCapture) {
    const pending = await api('/biometria/solicitacoes');
    const requests = panel('Cadastros solicitados no totem');
    if (pending.length) element('p', 'Confira a identidade presencialmente e associe o e-mail a um cadastro ativo antes de aprovar.', requests);
    table(requests, [['email', 'E-mail informado']], pending, (cell, item) => {
      const path = '/biometria/solicitacoes/' + item.id;
      action(cell, 'Aprovar', async () => {
        if (confirm('Você conferiu a identidade e o e-mail desta pessoa?')) await mutate(path + '/aprovar', 'POST');
      });
      action(cell, 'Descartar', async () => {
        if (confirm('Descartar as capturas desta solicitação?')) await mutate(path, 'DELETE');
      });
    });
  }
  const state = {ativo: 'true', busca: '', offset: 0};
  const editor = panel('Novo visitante');
  const filters = panel('Buscar visitantes');
  const results = panel('Cadastros');
  const history = panel('Histórico do visitante');
  history.hidden = true;
  const biometrics = panel('Biometria');
  biometrics.hidden = true;
  function edit(person) {
    editor.replaceChildren();
    element('h2', person ? 'Editar visitante' : 'Novo visitante', editor);
    form(editor, [field('nome', 'Nome', 'text', person?.nome), field('email', 'E-mail', 'email', person?.email, true),
      field('telefone', 'Telefone', 'tel', person?.telefone, true)], 'Salvar', data =>
      mutate(person ? '/visitantes/' + person.id : '/visitantes', person ? 'PATCH' : 'POST',
        {...data, email: data.email || null, telefone: data.telefone || null}));
    editor.querySelector('input').focus();
  }
  async function list() {
    const rows = await api('/visitantes?' + query(state));
    results.replaceChildren();
    table(results, [['nome', 'Nome'], ['email', 'E-mail'], ['telefone', 'Telefone']], rows, (cell, item) => {
      action(cell, 'Editar', () => edit(item));
      if (item.ativo) action(cell, 'Biometria', () => biometricEditor(item, biometrics, canCapture));
      action(cell, 'Histórico', async () => {
        const visits = await api('/visitas?visitante_id=' + item.id);
        history.hidden = false;
        history.replaceChildren();
        element('h2', 'Visitas de ' + item.nome, history);
        table(history, visitColumns, visits);
        history.scrollIntoView();
      });
      if (item.ativo) action(cell, 'Desativar', async () => {
        if (confirm('Desativar este visitante?')) await mutate('/visitantes/' + item.id + '/desativar', 'POST');
      });
      if (admin() && !item.ativo) action(cell, 'Excluir definitivamente', async () => {
        if (confirm('Excluir permanentemente este cadastro?')) await mutate('/visitantes/' + item.id, 'DELETE');
      });
    });
    if (state.offset) action(results, 'Anterior', async () => { state.offset -= 20; await list(); });
    if (rows.length === 20) action(results, 'Próxima', async () => { state.offset += 20; await list(); });
  }
  edit();
  form(filters, [field('busca', 'Nome ou e-mail', 'search', '', true),
    choice('ativo', 'Situação', [['true', 'Ativos'], ['false', 'Desativados']])], 'Filtrar', async data => {
    Object.assign(state, data, {offset: 0});
    await list();
  });
  await list();
}

function localInput(value) {
  if (!value) return '';
  const date = new Date(value);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

async function references() {
  const [departments, hosts] = await Promise.all([api('/departamentos'), api('/anfitrioes')]);
  return {departments, hosts};
}

function visitorPicker(parent, callback, includeInactive = false) {
  const results = element('div', undefined, parent);
  const fields = [field('busca', includeInactive ? 'Buscar visitante' : 'Buscar visitante ativo', 'search', '', true)];
  if (includeInactive) fields.push(choice('ativo', 'Cadastro', [['true', 'Ativos'], ['false', 'Desativados']]));
  form(parent, fields, 'Buscar', async ({busca, ativo = 'true'}) => {
    const rows = await api('/visitantes?' + query({busca, ativo, limite: 20}));
    results.replaceChildren();
    if (!rows.length) element('p', 'Nenhum visitante encontrado.', results);
    for (const item of rows) action(results, item.nome, () => callback(item));
  });
}

function visitFields(item, departments, hosts) {
  return [
    choice('departamento_id', 'Departamento', [['', 'Selecione'], ...options(departments)], item?.departamento_id),
    choice('anfitriao_id', 'Anfitrião', [['', 'Selecione'], ...options(hosts)], item?.anfitriao_id),
    field('finalidade', 'Finalidade', 'text', item?.finalidade)
  ];
}

async function appointments() {
  const {departments, hosts} = operator() ? await references() : {departments: await api('/departamentos'), hosts: []};
  let editor;
  function edit(person, item) {
    document.querySelector('#appointment-editor')?.remove();
    const box = element('div', undefined, editor);
    box.id = 'appointment-editor';
    element('p', 'Visitante: ' + person.nome, box);
    form(box, [...visitFields(item, departments, hosts),
      field('inicio', 'Início', 'datetime-local', localInput(item?.inicio)),
      field('fim', 'Fim', 'datetime-local', localInput(item?.fim))], item ? 'Reagendar' : 'Agendar', data =>
      mutate(item ? '/agendamentos/' + item.id : '/agendamentos', item ? 'PUT' : 'POST', {
        ...data, visitante_id: person.id, inicio: new Date(data.inicio).toISOString(), fim: new Date(data.fim).toISOString()
      }));
    box.scrollIntoView({block: 'nearest'});
  }
  if (operator()) {
    editor = panel('Novo agendamento');
    visitorPicker(editor, person => edit(person));
  }
  const filters = panel('Filtrar agendamentos');
  const results = panel('Agendamentos');
  async function list(data = {}) {
    const rows = await api('/agendamentos?' + query(data));
    results.replaceChildren();
    table(results, appointmentColumns, rows, (cell, item) => {
      if (item.status !== 'agendado') return;
      action(cell, 'Mostrar código', () => message('Código de chegada: ' + item.codigo));
      if (operator()) {
        action(cell, 'Reagendar', () => edit({id: item.visitante_id, nome: item.visitante}, item));
        action(cell, 'Cancelar', async () => {
          if (confirm('Cancelar este agendamento?')) await mutate('/agendamentos/' + item.id + '/cancelar', 'POST');
        });
      }
    });
  }
  const filtersFields = [field('dia', 'Data', 'date', '', true),
    choice('status', 'Situação', [['', 'Todas'], ['agendado', 'Agendado'], ['cancelado', 'Cancelado'], ['entrada_registrada', 'Entrada registrada']], '', true),
    choice('departamento_id', 'Departamento', [['', 'Todos'], ...options(departments)], '', true)];
  if (operator()) filtersFields.push(choice('anfitriao_id', 'Anfitrião', [['', 'Todos'], ...options(hosts)], '', true));
  form(filters, filtersFields, 'Filtrar', list);
  await list();
}

async function walkInPanel() {
  const {departments, hosts} = await references();
  const box = panel('Visita avulsa');
  box.id = 'walk-in';
  const editor = element('div', undefined, box);
  visitorPicker(box, person => {
    editor.replaceChildren();
    element('p', 'Visitante: ' + person.nome, editor);
    form(editor, visitFields(null, departments, hosts), 'Registrar visita avulsa', data =>
      mutate('/visitas/avulsa', 'POST', {...data, visitante_id: person.id}));
  });
  return box;
}

async function history() {
  const departments = await api('/departamentos?ativos=false');
  const filters = panel('Filtrar visitas');
  const results = panel('Visitas');
  let selectedVisitor = '';
  let data = {};
  async function list(next = data) {
    data = next;
    const rows = await api('/visitas?' + query({...data, visitante_id: selectedVisitor}));
    results.replaceChildren();
    table(results, visitColumns, rows);
  }
  form(filters, [field('de', 'De', 'date', '', true), field('ate', 'Até', 'date', '', true),
    choice('status', 'Situação', [['', 'Todas'], ['presente', 'Presente'], ['concluida', 'Concluída']], '', true),
    choice('departamento_id', 'Departamento', [['', 'Todos'], ...options(departments)], '', true)], 'Filtrar', list);
  if (operator()) {
    const visitor = element('p', 'Todos os visitantes', filters);
    visitorPicker(filters, async item => { selectedVisitor = item.id; visitor.textContent = item.nome; await list(); }, true);
    action(filters, 'Limpar filtro de visitante', async () => { selectedVisitor = ''; visitor.textContent = 'Todos os visitantes'; await list(); });
    action(filters, 'Exportar CSV', async () => {
      const file = await api('/relatorios/visitas.csv?' + query({...data, visitante_id: selectedVisitor}), 'GET', undefined, true);
      const url = URL.createObjectURL(await file.blob());
      const link = element('a');
      link.href = url;
      link.download = 'visitas.csv';
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
  }
  await list();
}

async function administration() {
  action(panel('Biometria de visitantes'), 'Gerenciar cadastros e fotos', async () => {
    page = 'Cadastro';
    await render();
  });
  const [departments, users, logs] = await Promise.all([api('/departamentos?ativos=false'), api('/usuarios'), api('/auditoria')]);
  const departmentEditor = panel('Novo departamento');
  function departmentForm(item) {
    departmentEditor.replaceChildren();
    element('h2', item ? 'Editar departamento' : 'Novo departamento', departmentEditor);
    form(departmentEditor, [field('nome', 'Nome', 'text', item?.nome), field('descricao', 'Descrição', 'text', item?.descricao, true), field('andar', 'Andar (0 = térreo)', 'number', item?.andar ?? 1)], 'Salvar',
      data => mutate(item ? '/departamentos/' + item.id : '/departamentos', item ? 'PUT' : 'POST', data));
  }
  departmentForm();
  table(panel('Departamentos'), [['nome', 'Nome'], ['descricao', 'Descrição'], ['andar', 'Andar'], ['ativo', 'Ativo']], departments, (cell, item) => {
    action(cell, 'Editar', () => departmentForm(item));
    if (item.ativo) action(cell, 'Desativar', () => mutate('/departamentos/' + item.id + '/desativar', 'POST'));
  });
  const accountEditor = panel('Nova conta');
  const roles = [['admin', 'Administrador'], ['recepcionista', 'Recepcionista'], ['anfitriao', 'Anfitrião']];
  function accountForm(item) {
    accountEditor.replaceChildren();
    element('h2', item ? 'Editar conta' : 'Nova conta', accountEditor);
    const fields = [field('nome', 'Nome', 'text', item?.nome),
      choice('perfil', 'Perfil', roles, item?.perfil ?? 'recepcionista')];
    if (item) fields.push(choice('ativo', 'Situação', [['true', 'Ativa'], ['false', 'Desativada']], String(item.ativo)));
    else fields.push(field('email', 'E-mail', 'email'), field('senha', 'Senha', 'password'));
    form(accountEditor, fields, 'Salvar', data => mutate(item ? '/usuarios/' + item.id : '/usuarios',
      item ? 'PUT' : 'POST', item ? {...data, ativo: data.ativo === 'true'} : data));
  }
  accountForm();
  table(panel('Contas'), [['nome', 'Nome'], ['email', 'E-mail'], ['perfil', 'Perfil'], ['ativo', 'Ativa']], users,
    (cell, item) => action(cell, 'Editar', () => accountForm(item)));
  table(panel('Auditoria'), [['criado_em', 'Quando'], ['usuario_id', 'Conta'], ['origem', 'Origem'],
    ['acao', 'Ação'], ['entidade', 'Entidade'], ['entidade_id', 'Registro']], logs);
  const reset = panel('Exclusão de dados');
  const warning = 'Esta ação apaga permanentemente visitantes, biometrias, solicitações, departamentos, agendamentos, visitas e a auditoria anterior. As contas de acesso serão mantidas.';
  element('p', warning, reset);
  action(reset, 'Excluir todos os dados', async () => {
    const phrase = 'EXCLUIR TODOS OS DADOS';
    const confirmation = prompt(warning + '\n\nDigite ' + phrase + ' para confirmar.');
    if (confirmation === null) return;
    if (confirmation !== phrase) throw new Error('A confirmação não corresponde. Nenhum dado foi excluído.');
    await api('/administracao/excluir-dados', 'POST', {confirmacao: confirmation});
    await render();
    message('Dados de cadastro, visitas e auditoria anterior excluídos.');
  });
}

function destination(parent, result) {
  if (result.departamento) {
    const floor = result.andar === 0 ? 'Térreo' : result.andar + 'º andar';
    element('p', result.departamento + ' · ' + floor, parent).className = 'destination';
  }
}

function selfEnroll() {
  title('Cadastrar meu rosto');
  const box = panel('Solicitar cadastro');
  element('p', 'Informe seu e-mail e capture três ângulos do seu rosto. A recepção confere a solicitação antes de ativar o cadastro.', box);
  const emailLabel = element('label', 'Seu e-mail', box);
  const email = element('input', undefined, emailLabel);
  email.type = 'email';
  email.required = true;
  const consentLabel = element('label', 'Autorizo o uso de meu rosto para confirmar chegadas.', box);
  const consent = element('input', undefined, consentLabel);
  consent.type = 'checkbox';
  const captures = element('div', undefined, box);
  const samples = [];
  const save = action(box, 'Enviar solicitação', async () => {
    if (!email.reportValidity() || !consent.checked || samples.length !== 3) return;
    const result = await api('/totem/facial/cadastro', 'POST', {
      email: email.value.trim(), autorizado: true, amostras: samples
    });
    title('Cadastro solicitado');
    const done = panel();
    done.classList.add('success');
    element('p', result.mensagem, done);
    action(done, 'Voltar ao totem', totem);
  }, true);
  save.disabled = true;
  consent.addEventListener('change', () => {
    stopCapture?.();
    captures.replaceChildren();
    samples.length = 0;
    save.disabled = true;
    if (!consent.checked) return;
    const hint = element('p', 'Olhe de frente e capture o rosto.', captures);
    stopCapture = camera(captures, descriptor => {
      if (samples.some(sample => distance(sample, descriptor) < .04)) throw new Error('Vire o rosto levemente e tente novamente.');
      if (samples.some(sample => distance(sample, descriptor) > .6)) throw new Error('As três capturas devem ser da mesma pessoa.');
      samples.push(descriptor);
      hint.textContent = ['','Capture com o rosto levemente para um lado.',
        'Capture com o rosto levemente para o outro lado.', 'Três capturas prontas. Envie a solicitação.'][samples.length];
      if (samples.length === 3) {
        stopCapture?.();
        captures.querySelector('button').hidden = true;
        save.disabled = false;
      }
    });
  });
  action(box, 'Voltar ao totem', totem);
}

async function totem() {
  setMode('totem');
  document.querySelector('#alternate').href = '/';
  document.querySelector('#alternate').textContent = 'Área da recepção';
  title('Confirme sua chegada');
  const [{simular_facial: simulate}, {facial_habilitado: facial}] = await Promise.all([
    api('/totem/config'), api('/configuracao')
  ]);
  function confirmation(result, path, data, faceRecognized = false) {
    title(faceRecognized ? 'Boas-vindas, ' + result.nome + '!' : 'Confirme sua chegada');
    const confirmBox = panel(faceRecognized ? 'Confirme sua chegada' : result.nome);
    element('p', 'Horário agendado: ' + new Date(result.inicio).toLocaleString('pt-BR'), confirmBox).className = 'meta';
    destination(confirmBox, result);
    action(confirmBox, 'Confirmar entrada', async () => {
      const confirmed = await api(path, 'POST', {...data, confirmar: true});
      title('Entrada autorizada');
      const done = panel(result.nome);
      done.classList.add('success');
      destination(done, confirmed.departamento ? confirmed : result);
      action(done, 'Próximo visitante', totem, true);
    }, true);
    action(confirmBox, 'Voltar', totem);
  }
  async function identify(data) {
    confirmation(await api('/totem/identificar', 'POST', data), '/totem/confirmar', data,
      data.metodo === 'facial_simulado');
  }
  if (facial) {
    const facialPanel = panel('Identificação facial');
    facialPanel.classList.add('totem-camera');
    element('p', 'Posicione o rosto diante da câmera. Se você já autorizou o cadastro, a busca começa automaticamente.', facialPanel);
    stopCapture = camera(facialPanel, async descritor => {
      const result = await api('/totem/facial/identificar', 'POST', {descritor});
      if (facialPanel.isConnected) confirmation(result, '/totem/facial/confirmar', {}, true);
    }, {automatic: true});
    action(facialPanel, 'Cadastrar meu rosto', selfEnroll);
  }
  const box = panel('Entrada por código');
  element('p', 'Informe o código do agendamento ou procure a recepção.', box);
  form(box, [field('codigo', 'Código do agendamento')], 'Continuar', data => identify({...data, metodo: 'manual'}));
  if (simulate) {
    const simulation = panel('Identificação facial simulada');
    element('p', 'Modo de demonstração com vetores fictícios. Para simular reconhecimento, informe também o código do agendamento.', simulation);
    form(simulation, [choice('resultado', 'Cenário', [['reconhecido', 'Reconhecido'], ['sem_rosto', 'Sem rosto'],
      ['multiplos', 'Múltiplos rostos'], ['camera', 'Câmera indisponível'], ['inconclusivo', 'Inconclusivo']]),
      field('codigo', 'Código do agendamento', 'text', '', true)], 'Simular', data => {
      const fixture = {samples: [{descriptor: Array(128).fill(0)}]};
      if (['reconhecido', 'inconclusivo'].includes(data.resultado)) {
        const descriptor = Array(128).fill(data.resultado === 'reconhecido' ? .01 : 1);
        data.resultado = matchFace(descriptor, [fixture]) ? 'reconhecido' : 'inconclusivo';
      }
      return identify({resultado: data.resultado, codigo: data.codigo || null, metodo: 'facial_simulado'});
    });
  }
}

const screens = {Painel: dashboard, Cadastro: visitors, Agendamentos: appointments,
  Histórico: history, Administração: administration};

async function render() {
  nav();
  title(page);
  await screens[page]();
}

if (location.pathname === '/totem') totem().catch(error => message(error.message, true));
else if (token) {
  api('/auth/me').then(identity => {
    user = identity;
    return render();
  }).catch(error => { login(); message(error.message, true); });
} else login();
