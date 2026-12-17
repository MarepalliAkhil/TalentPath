/**
 * D-184: asks for the microphone once, for voice typing in the popup. The stream is stopped at once:
 * nothing is recorded. Then it says to go back to the popup and tap the microphone again.
 */
import '../popup/popup.css';
import { h } from '../popup/dom';
import { DENIED_HELP, VOICE_NOTE } from '../lib/voice';

const app = document.getElementById('app')!;
const status = h('p', { className: 'note', role: 'status' });

async function ask() {
  status.className = 'note';
  status.textContent = 'Waiting for your answer in the browser prompt...';
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    stream.getTracks().forEach((t) => t.stop()); // nothing is recorded
    await chrome.storage.local.set({ micAllowed: true });
    status.className = 'note ok';
    status.textContent = 'Done. Go back to the TalentPath popup and tap the microphone again. This tab closes by itself.';
    setTimeout(() => window.close(), 2500);
  } catch (error) {
    const denied = error instanceof DOMException && (error.name === 'NotAllowedError' || error.name === 'SecurityError');
    status.className = 'note error';
    status.textContent = denied ? DENIED_HELP : 'No microphone was found. Check that one is connected, then try again.';
  }
}

app.append(
  h('header', { className: 'header' }, h('img', { src: 'logo.png', alt: '', className: 'logo' }), h('h1', {}, 'Allow the microphone')),
  h(
    'p',
    {},
    'Voice typing in the TalentPath popup needs the microphone. Browsers cannot ask from inside a popup, so they ask here, once.',
  ),
  h('p', { className: 'muted' }, VOICE_NOTE),
  h('button', { type: 'button', className: 'btn', onClick: () => void ask() }, 'Allow the microphone'),
  status,
);
