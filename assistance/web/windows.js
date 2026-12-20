'use strict';

// The same guide runs as a local file or next to an attended portal session.
function windowsGuide(local, reportReady, endPortal) {
  const get = id => document.getElementById(id);
  const pages = [...get('setup').querySelectorAll('.step')];
  const labels = [...get('setup').querySelectorAll('.steps button')];
  const next = get('advance');
  const toggle = get('toggleSetup');
  const readyText = 'I have Radmin VPN and RemoteUtility ready for our appointment.';
  let step = 0;
  let active = false;
  let reported = false;

  function show(visible) {
    get('setup').hidden = !visible;
    document.body.classList.toggle('guided', visible);
    toggle.textContent = visible ? 'Hide Windows setup' : 'Windows setup';
    toggle.setAttribute('aria-expanded', String(visible));
  }

  function update() {
    const actions = ['Both apps are ready', 'Continue to check-in', 'Disconnect steps',
      active ? 'Finish and end portal session' : 'Finish guide', 'Start over'];
    next.textContent = actions[step];
    next.disabled = step === 3 && !(get('utilityClosed').checked && get('vpnLeft').checked);
    get('back').hidden = step === 0 || step === 4;
    get('reportReady').textContent = active ? 'Tell technician I’m ready' : local ? 'Copy ready message' : 'Go to portal';
    get('reportReady').disabled = reported;
    get('readyHelp').textContent = active
      ? 'Send a short readiness update to the technician in this portal.'
      : local ? 'Copy the message to share it with your technician in your usual conversation.'
        : 'Use your private portal number to review the request. You can send a readiness update once you accept.';
  }

  function openStep(index, focus = true) {
    step = index;
    pages.forEach((page, i) => { page.hidden = step !== i; });
    labels.forEach((label, i) => {
      if (i === step) label.setAttribute('aria-current', 'step');
      else label.removeAttribute('aria-current');
    });
    get('utilityClosed').checked = get('vpnLeft').checked = false;
    update();
    if (focus && !get('setup').hidden) pages[step].querySelector('h2').focus();
  }

  get('reportReady').onclick = async () => {
    if (active) {
      get('reportReady').disabled = true;
      reportReady();
      return;
    }
    if (!local) {
      get('portalCard').scrollIntoView({block: 'center'});
      get('title').focus({preventScroll: true});
      return;
    }
    try {
      await navigator.clipboard.writeText(readyText);
      if (!active) get('readyFeedback').textContent = 'Copied. Paste it into your conversation.';
    } catch {
      if (!active) get('readyFeedback').textContent = readyText;
    }
  };

  next.onclick = () => {
    if (step === 3 && active) endPortal();
    if (step === 4) get('readyFeedback').textContent = '';
    openStep((step + 1) % pages.length);
  };
  get('back').onclick = () => openStep(step - 1);
  get('finishChecks').onchange = update;
  labels.forEach((label, index) => { label.onclick = () => openStep(index); });
  const updateNetwork = () => { get('offline').hidden = navigator.onLine; };
  window.addEventListener('online', updateNetwork);
  window.addEventListener('offline', updateNetwork);
  updateNetwork();
  toggle.hidden = local;
  toggle.onclick = () => show(get('setup').hidden);
  get('privacyBadge').hidden = true;
  get('localInfo').hidden = !local;
  for (const id of ['portalCard', 'summary', 'portalFooter']) get(id).hidden = local;
  show(local || location.pathname === '/windows');
  openStep(0, false);

  return {
    setSession(approved) {
      active = approved;
      reported = false;
      get('readyFeedback').textContent = '';
      if (active && step >= 3) openStep(0);
      else update();
    },
    acknowledge() {
      reported = true;
      get('readyFeedback').textContent = 'Check-in sent to your technician.';
      update();
    },
  };
}
