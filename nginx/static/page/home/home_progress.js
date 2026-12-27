// How far a track has played: a bar between the position and the length. It
// moves on by itself until it is told otherwise.
import { clock } from '../../shared/state_view.js';

const TICK_MS = 1000;
let now = null;

function paint(row) {
  const { position, at, length } = row.track;
  const reached = Math.min(length, Math.max(0, position + (at ? now() - at : 0)));
  row.children[0].textContent = clock(reached);
  row.children[1].firstChild.style.width = (100 * reached) / length + '%';
  row.children[2].textContent = clock(length);
}

export function initProgress(applianceTime) {
  now = applianceTime;
  setInterval(() => document.querySelectorAll('.track-progress:not([hidden])').forEach(paint), TICK_MS);
}

export function buildProgress() {
  const row = document.createElement('div');
  row.className = 'track-progress';
  row.hidden = true;
  row.innerHTML = '<span></span><div><i></i></div><span></span>';
  return row;
}

// track: { position, at, length } in seconds, or null when it is not known.
// at is when the position was read, by the appliance's clock; none: it stands still.
export function drawProgress(row, track) {
  row.hidden = !track;
  row.track = track;
  if (track) paint(row);
}
