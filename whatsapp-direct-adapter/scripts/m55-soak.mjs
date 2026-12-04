#!/usr/bin/env node
import { createWriteStream, mkdirSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { randomUUID } from 'node:crypto';
import { setTimeout as sleep } from 'node:timers/promises';
import { pathToFileURL } from 'node:url';

const PRESETS = new Map([
  ['15m', 15 * 60_000],
  ['1h', 60 * 60_000],
  ['6h', 6 * 60 * 60_000],
  ['24h', 24 * 60 * 60_000],
]);
const SYNTHETIC_RECIPIENT_PATTERN = /^628500\d{6,7}$/;
const WORKLOAD = ['Halo', 'Katalog', 'Paket', 'm55-invalid-command'];

function loopbackUrl(raw, name) {
  let url;
  try {
    url = new URL(raw);
  } catch {
    throw new Error(`${name} must be a valid loopback HTTP URL.`);
  }
  if (
    url.protocol !== 'http:' ||
    !['127.0.0.1', 'localhost', '::1'].includes(url.hostname) ||
    url.username ||
    url.password ||
    url.search ||
    url.hash
  ) {
    throw new Error(`${name} must target a local loopback HTTP endpoint without credentials or query parameters.`);
  }
  return url;
}

function parsePreset(argv) {
  const index = argv.indexOf('--preset');
  if (index === -1 || !argv[index + 1] || !PRESETS.has(argv[index + 1])) {
    throw new Error('Usage: npm run soak:m55 -- --preset <15m|1h|6h|24h>');
  }
  return argv[index + 1];
}

async function requestJson(url, options = {}) {
  const response = await fetch(url, {
    ...options,
    signal: AbortSignal.timeout(10_000),
  });
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(`Local endpoint returned HTTP ${response.status}.`);
  }
  if (!body || typeof body !== 'object') {
    throw new Error('Local endpoint returned a non-JSON response.');
  }
  return body;
}

async function simulateInbound(adapterUrl, apiKey, eventId, recipient, text) {
  return requestJson(new URL('/v1/messages/simulate-inbound', adapterUrl), {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-Service-Auth': apiKey,
    },
    body: JSON.stringify({
      id: eventId,
      sender: recipient,
      text,
      message_type: 'text',
    }),
  });
}

async function writeRecord(stream, record) {
  if (!stream.write(`${JSON.stringify(record)}\n`)) {
    await new Promise((resolveDrain, reject) => {
      stream.once('drain', resolveDrain);
      stream.once('error', reject);
    });
  }
}

async function main() {
  const preset = parsePreset(process.argv.slice(2));
  const durationMs = PRESETS.get(preset);
  const adapterUrl = loopbackUrl(
    process.env.BICONNECT_M55_ADAPTER_URL ?? 'http://127.0.0.1:18788',
    'BICONNECT_M55_ADAPTER_URL',
  );
  const backendUrl = loopbackUrl(
    process.env.BICONNECT_M55_BACKEND_URL ?? 'http://127.0.0.1:18792',
    'BICONNECT_M55_BACKEND_URL',
  );
  const isolationConfirmed = process.env.BICONNECT_M55_ISOLATED_SERVICES === 'YES';
  const apiKey = process.env.BICONNECT_M55_ADAPTER_API_KEY ?? '';
  const recipient = process.env.BICONNECT_M55_TEST_RECIPIENT ?? '';
  if (!isolationConfirmed) {
    throw new Error('Set BICONNECT_M55_ISOLATED_SERVICES=YES only after confirming both services use isolated MOCK/test configuration and a disposable database.');
  }
  if (apiKey.length < 16) {
    throw new Error('BICONNECT_M55_ADAPTER_API_KEY must be explicitly configured.');
  }
  if (!SYNTHETIC_RECIPIENT_PATTERN.test(recipient)) {
    throw new Error('BICONNECT_M55_TEST_RECIPIENT must be a synthetic 628500xxxxxx identity.');
  }

  const runId = `m55-${Date.now()}-${randomUUID().slice(0, 8)}`;
  const outputPath = resolve(
    process.env.BICONNECT_M55_EVIDENCE_FILE ?? `test-results/${runId}.jsonl`,
  );
  mkdirSync(dirname(outputPath), { recursive: true });
  const stream = createWriteStream(outputPath, { flags: 'wx', mode: 0o600 });
  const startedAt = new Date().toISOString();
  const startMonotonic = performance.now();
  const counters = {
    requests: 0,
    processed: 0,
    duplicates_detected: 0,
    conflicts_detected: 0,
    failures: 0,
    latenciesMs: [],
  };
  let recordSequence = 0;

  try {
    const adapterHealth = await requestJson(new URL('/health', adapterUrl));
    if (
      adapterHealth.mode !== 'MOCK' ||
      adapterHealth.production_blocked !== true ||
      adapterHealth.emergency_stop_active !== false ||
      adapterHealth.recipient_configured !== true
    ) {
      throw new Error('Adapter preflight failed: expected MOCK, production blocked, emergency stop state observable, and configured recipient.');
    }
    const expectedMaskedRecipient = `${recipient.slice(0, 3)}***${recipient.slice(-4)}`;
    if (adapterHealth.recipient_masked !== expectedMaskedRecipient) {
      throw new Error('Adapter test recipient does not match the explicitly synthetic identity.');
    }

    const backendHealth = await requestJson(new URL('/health', backendUrl));
    if (!(backendHealth.ok === true || backendHealth.status === 'ok')) {
      throw new Error('Backend health preflight failed.');
    }

    await writeRecord(stream, {
      type: 'run_started',
      run_id: runId,
      preset,
      requested_duration_ms: durationMs,
      started_at: startedAt,
      adapter_mode: adapterHealth.mode,
      production_blocked: adapterHealth.production_blocked,
      backend_health: 'ok',
      workload: WORKLOAD,
      recipient_class: 'synthetic-only',
    });

    let cycle = 0;
    const endMonotonic = startMonotonic + durationMs;
    while (performance.now() < endMonotonic) {
      cycle += 1;
      const workload = cycle % 4 === 0 ? [...WORKLOAD, ...WORKLOAD.slice(0, 2)] : WORKLOAD;
      const firstEventSequence = recordSequence + 1;
      const outcomes = await Promise.all(
        workload.map(async (text, index) => {
          const eventSequence = ++recordSequence;
          const eventId = `${runId}-${String(eventSequence).padStart(8, '0')}`;
          const started = performance.now();
          counters.requests += 1;
          try {
            const response = await simulateInbound(adapterUrl, apiKey, eventId, recipient, text);
            const result = response.bridge_result;
            if (
              response.status !== 'SIMULATED' ||
              result?.accepted !== true ||
              result?.status !== 'PROCESSED' ||
              typeof result.reply_phase !== 'string' ||
              result.outbound_status !== 'DISPATCHED'
            ) {
              throw new Error('Bidirectional MOCK contract did not process the inbound event and dispatch its reply.');
            }
            const latencyMs = Math.round(performance.now() - started);
            counters.processed += 1;
            counters.latenciesMs.push(latencyMs);
            return {
              type: 'event',
              run_id: runId,
              cycle,
              event_sequence: eventSequence,
              workload_index: index,
              result: result.status,
              reply_phase: result.reply_phase ?? null,
              outbound_status: result.outbound_status ?? null,
              latency_ms: latencyMs,
            };
          } catch (error) {
            counters.failures += 1;
            return {
              type: 'event_failed',
              run_id: runId,
              cycle,
              event_sequence: eventSequence,
              failure: error instanceof Error ? error.message : 'unknown failure',
              elapsed_ms: Math.round(performance.now() - started),
            };
          }
        }),
      );
      for (const outcome of outcomes) {
        await writeRecord(stream, outcome);
      }
      if (counters.failures > 0) {
        throw new Error('A simulated inbound event failed; stopping the soak run fail-closed.');
      }

      const duplicateId = `${runId}-${String(firstEventSequence).padStart(8, '0')}`;
      counters.requests += 1;
      const duplicate = await simulateInbound(adapterUrl, apiKey, duplicateId, recipient, workload[0]);
      if (
        duplicate.status !== 'SIMULATED' ||
        duplicate.bridge_result?.accepted !== false ||
        duplicate.bridge_result?.duplicate !== true ||
        duplicate.bridge_result?.status !== 'DUPLICATE_IGNORED'
      ) {
        counters.failures += 1;
        throw new Error('Identical inbound retry did not fail closed as a duplicate.');
      }
      counters.duplicates_detected += 1;
      await writeRecord(stream, {
        type: 'duplicate_retry',
        run_id: runId,
        cycle,
        result: duplicate.bridge_result.status,
      });

      if (cycle % 4 === 0) {
        counters.requests += 1;
        const conflict = await simulateInbound(
          adapterUrl,
          apiKey,
          duplicateId,
          recipient,
          'm55-payload-conflict',
        );
        if (
          conflict.status !== 'SIMULATED' ||
          conflict.bridge_result?.accepted !== false ||
          conflict.bridge_result?.status !== 'INBOUND_IDENTITY_CONFLICT'
        ) {
          counters.failures += 1;
          throw new Error('Conflicting payload reuse was not rejected by the inbound identity guard.');
        }
        counters.conflicts_detected += 1;
        await writeRecord(stream, {
          type: 'payload_conflict',
          run_id: runId,
          cycle,
          result: conflict.bridge_result.status,
        });
      }

      const currentAdapterHealth = await requestJson(new URL('/health', adapterUrl));
      const currentBackendHealth = await requestJson(new URL('/health', backendUrl));
      if (
        currentAdapterHealth.mode !== 'MOCK' ||
        currentAdapterHealth.production_blocked !== true ||
        currentAdapterHealth.emergency_stop_active !== false ||
        !(currentBackendHealth.ok === true || currentBackendHealth.status === 'ok')
      ) {
        throw new Error('Local service safety/health preflight regressed during the soak run.');
      }
      await sleep(Math.min(60_000, Math.max(0, endMonotonic - performance.now())));
    }

    const elapsedMs = Math.round(performance.now() - startMonotonic);
    const sortedLatencies = [...counters.latenciesMs].sort((a, b) => a - b);
    const summary = {
      type: 'run_completed',
      run_id: runId,
      preset,
      started_at: startedAt,
      finished_at: new Date().toISOString(),
      elapsed_ms: elapsedMs,
      requests: counters.requests,
      processed: counters.processed,
      duplicates_detected: counters.duplicates_detected,
      conflicts_detected: counters.conflicts_detected,
      failures: counters.failures,
      latency_p50_ms: sortedLatencies.length ? sortedLatencies[Math.floor((sortedLatencies.length - 1) * 0.5)] : null,
      latency_p95_ms: sortedLatencies.length ? sortedLatencies[Math.floor((sortedLatencies.length - 1) * 0.95)] : null,
      isolated_services_only: true,
      live_whatsapp_used: false,
      payment_mode: 'not-exercised',
      voucher_mode: 'not-exercised',
    };
    if (elapsedMs < durationMs || counters.failures > 0) {
      throw new Error('Soak acceptance failed: incomplete elapsed duration or one or more failed events.');
    }
    await writeRecord(stream, summary);
    await new Promise((resolveFinish, rejectFinish) => {
      stream.end(resolveFinish);
      stream.once('error', rejectFinish);
    });
    console.log(JSON.stringify({ ...summary, evidence_file: outputPath }, null, 2));
  } catch (error) {
    const failure = {
      type: 'run_failed',
      run_id: runId,
      preset,
      started_at: startedAt,
      failed_at: new Date().toISOString(),
      elapsed_ms: Math.round(performance.now() - startMonotonic),
      requests: counters.requests,
      processed: counters.processed,
      duplicates_detected: counters.duplicates_detected,
      conflicts_detected: counters.conflicts_detected,
      failures: Math.max(1, counters.failures),
      reason: error instanceof Error ? error.message : 'unknown failure',
    };
    await writeRecord(stream, failure);
    await new Promise((resolveFinish) => stream.end(resolveFinish));
    console.error(JSON.stringify({ ...failure, evidence_file: outputPath }, null, 2));
    process.exitCode = 1;
  }
}

if (import.meta.url === pathToFileURL(process.argv[1] ?? '').href) {
  main().catch((error) => {
    console.error(error instanceof Error ? error.message : 'M55 soak failed.');
    process.exitCode = 1;
  });
}
