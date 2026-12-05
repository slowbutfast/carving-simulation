/** Async toolpath jobs: polling, progress, cancellation and failure text. */

import {
  JOB_POLL_INTERVAL_MS,
  JOB_MAX_TRANSIENT_FAILURES,
  JOB_PHASE_LABELS,
  dom,
  view,
} from './context.js';
import { appendDiagnostic, setStatusState, setStatusText } from './status.js';

export function phaseLabel(phase) {
  if (!phase) return 'Generating';
  return JOB_PHASE_LABELS.get(phase) || String(phase);
}

/**
 * `aria-live="polite"` announces every text change, so the label is written
 * only when the phase really changed (once per phase, not once per tick).
 */
export function setProgressLabel(text) {
  const label = dom['progress-label'];
  if (label && label.textContent !== text) label.textContent = text;
}

export function resetProgress() {
  if (dom['progress-fill']) dom['progress-fill'].style.width = '0%';
  if (dom['progress-bar']) dom['progress-bar'].setAttribute('aria-valuenow', '0');
  if (dom['progress-pct']) dom['progress-pct'].textContent = '0%';
  if (dom['progress-elapsed']) dom['progress-elapsed'].textContent = '0 s';
  setProgressLabel('Sculpting');
}

export function showProcessingOverlay() {
  resetProgress();
  if (dom['processing-overlay']) dom['processing-overlay'].hidden = false;
}

export function hideProcessingOverlay() {
  if (dom['processing-overlay']) dom['processing-overlay'].hidden = true;
}

export function updateProgressElapsed() {
  if (!view.activeJob || !dom['progress-elapsed']) return;
  const seconds = Math.max(0, (Date.now() - view.activeJob.startedAt) / 1000);
  dom['progress-elapsed'].textContent = `${seconds.toFixed(1)} s`;
}

/** One poll tick: bar width, aria value, percentage, elapsed and phase label. */
export function updateProgress(status) {
  const raw = Number(status && status.progress);
  const fraction = Number.isFinite(raw) ? Math.min(1, Math.max(0, raw)) : 0;
  const percent = Math.round(fraction * 100);
  if (dom['progress-fill']) dom['progress-fill'].style.width = `${fraction * 100}%`;
  if (dom['progress-bar']) dom['progress-bar'].setAttribute('aria-valuenow', String(percent));
  if (dom['progress-pct']) dom['progress-pct'].textContent = `${percent}%`;
  setProgressLabel(phaseLabel(status && status.phase));
  updateProgressElapsed();
}

/**
 * One job-API round trip.  Unlike `requestJson` this keeps the HTTP status and
 * the parsed body, so 202/404/422/429/5xx each take their own path, and it
 * flags transient failures (network, 5xx) so the poller can retry them.
 */
export async function jobRequest(url, options = {}) {
  let response;
  try {
    response = await fetch(url, options);
  } catch (error) {
    return { status: 0, ok: false, body: null, transient: true, failure: error.message };
  }
  let text = '';
  try {
    text = await response.text();
  } catch (error) {
    return {
      status: response.status,
      ok: false,
      body: null,
      transient: response.status >= 500,
      failure: error.message,
    };
  }
  let body = null;
  if (text) {
    try {
      body = JSON.parse(text);
    } catch {
      body = null;
    }
  }
  return {
    status: response.status,
    ok: response.ok,
    body,
    transient: response.status >= 500,
    failure: null,
  };
}

/** First human-readable message out of an error body (`detail` or `message`). */
export function jobErrorText(body) {
  if (!body || typeof body !== 'object') return null;
  const detail = body.detail;
  const diagnostics = detail && typeof detail === 'object' ? detail.diagnostics : null;
  if (Array.isArray(diagnostics) && diagnostics.length) {
    const first = diagnostics[0] || {};
    const message = String(first.message || first.code || '').trim();
    if (message) return message;
  }
  if (Array.isArray(detail) && detail.length) {
    // FastAPI's own request-validation shape: [{ loc, msg, type }].
    const first = detail[0] || {};
    return String(first.msg || first.message || JSON.stringify(first));
  }
  if (typeof detail === 'string' && detail.trim()) return detail;
  if (typeof body.message === 'string' && body.message.trim()) return body.message;
  if (detail && typeof detail === 'object') return JSON.stringify(detail);
  return null;
}

export function jobFailureMessage(result) {
  if (result.status === 0) return 'Lost contact with the server while generating the toolpath.';
  if (result.status >= 500) return 'The server could not generate the toolpath. Try again.';
  return jobErrorText(result.body) || `Toolpath generation failed (HTTP ${result.status}).`;
}

/**
 * Report a failed job from its error body.
 *
 * `body` is the whole error payload (or a plain string for the client-side
 * failures that never reached the server). Every diagnostic is listed, then the
 * exception and its traceback when the server sent them.
 */
export function reportJobFailure(body, message = null) {
  const text =
    message ||
    (typeof body === 'string' ? body : null) ||
    jobErrorText(body) ||
    'Toolpath generation failed. Try again.';
  if (dom['sculpt-hint']) dom['sculpt-hint'].textContent = 'error';
  setStatusState('ERROR', 'collision');
  setStatusText(text);
  console.error('[carver] generation failed', body);

  const detail =
    body && typeof body === 'object' && !Array.isArray(body) ? body.detail : null;
  const diagnostics =
    detail && typeof detail === 'object' && Array.isArray(detail.diagnostics)
      ? detail.diagnostics
      : [];
  for (const diagnostic of diagnostics) appendDiagnostic(diagnostic);

  if (detail && typeof detail === 'object' && detail.exception) {
    const type = String(detail.exception.type || 'Error');
    const exceptionMessage = String(detail.exception.message ?? '');
    appendDiagnostic({
      code: 'API_ERROR',
      severity: 'error',
      message: exceptionMessage ? `${type}: ${exceptionMessage}` : type,
      count: 1,
    });
    if (Array.isArray(detail.traceback) && detail.traceback.length) {
      appendDiagnostic({
        code: 'TRACEBACK',
        severity: 'error',
        message: '',
        count: 1,
        traceback: detail.traceback.map(String),
      });
    }
  } else {
    // Every failed job still records one API_ERROR (xp-studio-ui), even when
    // it also lists the backend diagnostics that explain it.
    appendDiagnostic({
      code: 'API_ERROR',
      severity: 'error',
      message: text,
      count: 1,
    });
  }
}

/** Chain the next tick with `setTimeout`; `visibilitychange` can resolve it early. */
export function waitForNextPoll(job) {
  return new Promise((resolve) => {
    job.wake = resolve;
    job.timer = window.setTimeout(() => {
      job.timer = null;
      job.wake = null;
      resolve();
    }, JOB_POLL_INTERVAL_MS);
  });
}

/** Returning to a visible tab polls at once instead of waiting out the tick. */
export function wakeActiveJob() {
  if (!view.activeJob) return;
  if (view.activeJob.timer) {
    window.clearTimeout(view.activeJob.timer);
    view.activeJob.timer = null;
  }
  const wake = view.activeJob.wake;
  view.activeJob.wake = null;
  if (wake) wake();
}

export function attachPageHide(job) {
  if (job.onPageHide) return;
  job.onPageHide = () => {
    // Best effort: the server cancels the worker and frees its semaphore.
    fetch(`/api/sculpt-and-sim/jobs/${encodeURIComponent(job.id)}`, {
      method: 'DELETE',
      keepalive: true,
    }).catch(() => {});
  };
  window.addEventListener('pagehide', job.onPageHide);
}

export function detachPageHide(job) {
  if (!job || !job.onPageHide) return;
  window.removeEventListener('pagehide', job.onPageHide);
  job.onPageHide = null;
}

/** The result is retained until this ack, so a late fetch can still succeed. */
export function acknowledgeJob(jobId) {
  fetch(`/api/sculpt-and-sim/jobs/${encodeURIComponent(jobId)}`, { method: 'DELETE' }).catch(
    () => {}
  );
}

export async function fetchJobResult(job) {
  const url = `/api/sculpt-and-sim/jobs/${encodeURIComponent(job.id)}/result`;
  for (let attempt = 0; attempt < 2; attempt += 1) {
    const result = await jobRequest(url);
    if (result.ok) {
      if (result.body) return result.body;
      reportJobFailure(result.body, 'The toolpath result arrived empty. Try again.');
      return null;
    }
    if (!result.transient || attempt > 0) {
      reportJobFailure(result.body, jobFailureMessage(result));
      return null;
    }
  }
  return null;
}

export async function pollJob(job) {
  const url = `/api/sculpt-and-sim/jobs/${encodeURIComponent(job.id)}`;
  for (;;) {
    const result = await jobRequest(url);
    if (!result.ok) {
      if (result.status === 404) {
        reportJobFailure(
          result.body,
          'The toolpath job expired. Press SCULPT & SIMULATE to try again.'
        );
        return null;
      }
      if (result.transient) {
        // Tolerate three consecutive dropped ticks, then give up cleanly.
        job.transientFailures += 1;
        if (job.transientFailures <= JOB_MAX_TRANSIENT_FAILURES) {
          await waitForNextPoll(job);
          continue;
        }
        reportJobFailure(result.body, 'Lost contact with the toolpath job. Try again.');
        return null;
      }
      reportJobFailure(result.body, jobFailureMessage(result));
      return null;
    }
    job.transientFailures = 0;
    const status = result.body || {};
    updateProgress(status);
    if (status.status === 'done') return fetchJobResult(job);
    if (status.status === 'error') {
      reportJobFailure(result.body, jobFailureMessage(result));
      return null;
    }
    if (status.status === 'cancelled' || status.status === 'cancelling') {
      if (dom['sculpt-hint']) dom['sculpt-hint'].textContent = 'cancelled';
      setStatusState('PAUSED', '');
      setStatusText(status.message || 'Toolpath generation cancelled.');
      return null;
    }
    await waitForNextPoll(job);
  }
}
