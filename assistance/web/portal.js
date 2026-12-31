'use strict';

const $ = id => document.getElementById(id);
// A standalone HTML file can be opened locally or served from a static website.
const local = location.protocol === 'file:' || location.pathname.endsWith('.html');
const tech = !local && location.pathname === '/technician';
const enroll = !local && location.pathname === '/enroll';
const customer = !tech && !enroll;
const fields = {cable: 'Cable connected', detection: 'Car detected in app', backup: 'Backup visible'};
const choices = {unknown: 'Not sure', yes: 'Yes', no: 'No'};
let socket, phase, timer;

const guide = customer && windowsGuide(local, () => send({action: 'ready'}), () => $('cancel').click());
$('role').textContent = tech ? 'Technician portal' : enroll ? 'Device enrollment' : 'Customer portal';
const heading = tech ? 'Request a session' : enroll ? 'Enroll this laptop' : 'Get help from your technician';
const intro = tech ? 'Use your enrolled laptop. The customer decides whether to share their checklist.'
  : enroll ? 'Only one laptop credential can be enrolled. Choose the built-in authenticator on this device.'
  : 'Create a private number, then review the request before sharing your answers.';

function checklist(answers) {
  $('checks').replaceChildren();
  for (const [key, name] of Object.entries(fields)) {
    if (customer) {
      const label = document.createElement('label');
      const select = document.createElement('select');
      select.id = key;
      for (const [value, text] of Object.entries(choices)) select.add(new Option(text, value));
      label.append(name, select);
      $('checks').append(label);
    } else if (answers) {
      const row = document.createElement('div');
      row.className = 'answer';
      const value = document.createElement('strong');
      value.textContent = choices[answers[key]];
      row.append(name, value);
      $('checks').append(row);
    }
  }
}

function render(state, badge, title, description, primary, cancel, seconds) {
  phase = state;
  $('heading').textContent = state === 'active' ? 'Support session' : heading;
  $('intro').textContent = state === 'active' ? 'Both participants can end this session at any time.' : intro;
  $('badge').className = state === 'active' ? 'live' : seconds ? 'wait' : '';
  $('badge').textContent = badge;
  $('title').textContent = title;
  $('description').textContent = description;
  $('feedback').textContent = '';
  $('sent').textContent = '';
  $('checkIn').hidden = true;
  $('checkIn').textContent = '';
  $('shareLink').hidden = !(tech && state === 'ready');
  $('linkStatus').textContent = '';
  $('send').disabled = false;
  $('note').hidden = true;
  $('note').textContent = '';
  $('notes').hidden = !(tech && state === 'active');
  $('ticket').hidden = state !== 'invite';
  if ($('ticket').hidden) $('code').textContent = '';
  $('prompt').hidden = $('number').hidden = customer || state !== 'ready';
  for (const [id, text] of [['primary', primary], ['cancel', cancel]]) {
    $(id).textContent = text || '';
    $(id).hidden = !text;
  }
  clearInterval(timer);
  $('clock').hidden = !seconds;
  if (seconds) {
    const deadline = performance.now() + seconds * 1000;
    function tick() {
      const left = Math.max(0, Math.ceil((deadline - performance.now()) / 1000));
      $('clock').textContent = Math.floor(left / 60) + ':' + String(left % 60).padStart(2, '0');
      if (left === 0) end('Time expired. Start again with a new number.');
    }
    tick();
    timer = setInterval(tick, 500);
  }
}

function ready() {
  $('number').value = '';
  $('copy').textContent = 'Copy';
  $('panelTitle').textContent = customer ? 'Your checklist' : tech ? 'Customer checklist' : 'Keep the device private';
  $('hint').textContent = customer ? 'These answers stay here until you accept. Choose “Not sure” if you haven’t checked.'
    : tech ? 'The three answers will appear here only after approval.' :
    'Use a device-bound credential. Synced passkeys are rejected. The portal keeps only the public credential and its counter.';
  checklist();
  if (customer) {
    render('ready', 'Private', 'Create a session number', 'Share the number directly with your technician. It expires in five minutes.', 'Create number');
  } else {
    $('number').type = enroll ? 'password' : 'text';
    $('number').inputMode = enroll ? 'text' : 'numeric';
    $('number').maxLength = enroll ? 64 : 11;
    $('number').placeholder = enroll ? 'Private setup code' : '000 000 000';
    $('prompt').textContent = enroll ? 'One-time setup code' : 'Customer session number';
    render('ready', 'Verification required', enroll ? 'Set up technician access' : 'Connect to a customer',
      enroll ? 'Enter the setup code from your server terminal. It expires after ten minutes.' :
        'Enter the nine digits the customer shared with you. Confirm your identity when prompted.',
      enroll ? 'Enroll laptop' : 'Request approval');
  }
}

function end(reason) {
  const previous = socket;
  socket = null;
  if (previous) previous.close();
  $('checks').replaceChildren();
  $('number').value = '';
  if (guide) guide.setSession(false);
  $('hint').textContent = 'If you used RemoteUtility or Radmin VPN, check those apps separately. Closing the portal only stops portal sharing.';
  render('end', 'Disconnected', 'Portal session closed', reason, enroll ? 'Open technician portal' : 'Start over');
}

function send(message) {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify(message));
  else end('Connection lost. A new session is required.');
}

async function receive(ws, data) {
  if (ws !== socket) return;
  switch (data.event) {
    case 'challenge': {
      try {
        const api = window.PublicKeyCredential;
        if (!api?.parseCreationOptionsFromJSON) throw new Error();
        const credential = enroll ?
          await navigator.credentials.create({publicKey: api.parseCreationOptionsFromJSON(data.options)}) :
          await navigator.credentials.get({publicKey: api.parseRequestOptionsFromJSON(data.options)});
        if (ws === socket) send({credential: credential.toJSON()});
      } catch {
        if (ws === socket) end('Device check could not finish. Use a current browser on the technician laptop and allow the device prompt.');
      }
      break;
    }
    case 'invite':
      render('invite', 'Waiting for technician', 'Your private number', 'Share this only with your technician. Your answers are still private.', null, 'Cancel', data.seconds);
      $('code').textContent = data.code.match(/.../g).join(' ');
      break;
    case 'waiting':
      render('waiting', 'Approval requested', 'Waiting for the customer', 'Your device was verified. The customer can now accept or deny the request.', null, 'Cancel request', data.seconds);
      break;
    case 'review':
      render('review', 'Device verified', 'Allow your technician to help?', 'Accept to share just the three answers in your checklist with the enrolled Bimmhacks technician. Deny if you weren’t expecting this.', 'Accept and share', 'Deny', data.seconds);
      $('cancel').focus();
      break;
    case 'accepted':
      render('active', 'Portal connected', tech ? 'Customer approved' : 'You’re sharing your checklist',
        tech ? 'The customer shared the answers shown here. You can send a suggestion or end the session.' :
          'Your technician can see your three answers. Use Windows setup to send a readiness update.', null, 'End portal session', data.seconds);
      if (guide) guide.setSession(true);
      if (tech) checklist(data.checks);
      else for (const key of Object.keys(fields)) $(key).disabled = true;
      $('hint').textContent = 'Answers shared at approval. No live vehicle data is available.';
      break;
    case 'ready':
      $('checkIn').hidden = false;
      $('checkIn').textContent = 'The customer reports both Windows apps are ready.';
      break;
    case 'readySent':
      guide.acknowledge();
      break;
    case 'note':
      $('note').hidden = false;
      $('note').textContent = 'From your technician — ' + data.text;
      break;
    case 'sent':
      $('send').disabled = false;
      $('sent').textContent = 'Suggestion sent.';
      break;
    case 'end':
      end(data.reason);
  }
}

$('form').onsubmit = event => {
  event.preventDefault();
  if (local) return;
  if (phase === 'end') {
    if (enroll) location.assign('/technician');
    else ready();
    return;
  }
  if (phase === 'review') {
    const data = {action: 'accept'};
    for (const key of Object.keys(fields)) data[key] = $(key).value;
    phase = 'accepting';
    $('primary').hidden = true;
    $('cancel').textContent = 'End session';
    for (const key of Object.keys(fields)) $(key).disabled = true;
    send(data);
    return;
  }
  if (phase !== 'ready') return;
  const value = $('number').value.replace(/\s/g, '');
  if ((tech && !/^\d{9}$/.test(value)) || (enroll && !value)) {
    $('feedback').textContent = tech ? 'Enter all nine digits.' : 'Enter the private setup code.';
    $('number').focus();
    return;
  }
  $('number').value = '';
  const first = customer ? {action: 'invite'} : tech ? {action: 'request', code: value} : {action: 'enroll', token: value};
  render('starting', 'Connecting', customer ? 'Requesting a number…' : 'Check your device', customer ?
    'Your answers stay private.' : 'Complete the verification prompt on this laptop.', null, 'Cancel');
  const ws = new WebSocket(location.origin.replace(/^http/, 'ws') + '/session');
  socket = ws;
  ws.onopen = () => { if (socket === ws) send(first); };
  ws.onmessage = e => receive(ws, JSON.parse(e.data));
  ws.onclose = () => { if (socket === ws) end('Disconnected. Check your internet connection and try again.'); };
};
$('cancel').onclick = () => {
  const deny = phase === 'review';
  if (socket?.readyState === WebSocket.OPEN) send({action: deny ? 'deny' : 'end'});
  end(deny ? 'Request declined. No answers were shared.' : 'You ended this session.');
};
$('send').onclick = () => {
  $('send').disabled = true;
  $('sent').textContent = '';
  send({action: 'note', note: $('advice').value});
};
$('copy').onclick = async () => {
  try {
    await navigator.clipboard.writeText($('code').textContent.replace(/ /g, ''));
    $('copy').textContent = 'Copied';
  } catch {
    $('feedback').textContent = 'Select the number to copy it manually.';
  }
};
const clientURL = location.origin + '/windows';
if (tech && location.hostname === 'localhost') {
  $('clientLink').textContent = 'Preview client setup';
  $('clientLink').onclick = () => window.open(clientURL, '_blank', 'noopener,noreferrer');
} else if (tech) {
  $('clientLink').onclick = async () => {
    try {
      await navigator.clipboard.writeText(clientURL);
      $('linkStatus').textContent = 'Client setup link copied.';
    } catch {
      $('linkStatus').textContent = clientURL;
    }
  };
}
window.addEventListener('pagehide', () => { if (socket) end('Portal session closed.'); });
if (local) {
  $('role').textContent = 'Windows 10 and 11';
  $('heading').textContent = 'Get ready for remote assistance';
  $('intro').textContent = 'Prepare your laptop for an appointment with your technician.';
} else {
  ready();
}
