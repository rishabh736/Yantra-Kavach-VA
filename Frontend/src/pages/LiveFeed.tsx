import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Pause, Play, Trash2 } from 'lucide-react';
import { Button, Card, Empty, ErrorNote, LiveBadge, PageHeader, Panel, cn } from '../components/ui';
import { usePlant } from '../context/PlantContext';
import { api } from '../services/api';
import type { IngestLogEntry } from '../types';

const MAX_SHOWN = 200;

/** The readings an ESP32 may send, under either naming scheme the backend accepts. */
const FIELDS: { label: string; keys: string[]; unit: string; decimals: number }[] = [
  { label: 'Temperature', keys: ['temperature_c', 'temperature'], unit: '°C', decimals: 1 },
  { label: 'Vibration', keys: ['vibration_rms', 'vibration'], unit: 'mm/s', decimals: 2 },
  { label: 'Sound', keys: ['sound_level', 'sound'], unit: 'dB', decimals: 1 },
  { label: 'Current', keys: ['current_a', 'current'], unit: 'A', decimals: 2 },
  { label: 'Voltage', keys: ['voltage_v', 'voltage'], unit: 'V', decimals: 1 },
  { label: 'Power', keys: ['power_w'], unit: 'W', decimals: 0 },
  { label: 'RPM', keys: ['rpm'], unit: 'rpm', decimals: 0 },
  { label: 'Sensor status', keys: ['sensor_status'], unit: '', decimals: 0 },
];

function parseRaw(raw: string): Record<string, unknown> | null {
  try {
    const v: unknown = JSON.parse(raw);
    return v && typeof v === 'object' && !Array.isArray(v) ? (v as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

function extract(raw: string): { label: string; value: string; unit: string }[] {
  const obj = parseRaw(raw);
  if (!obj) return [];
  const out: { label: string; value: string; unit: string }[] = [];
  for (const f of FIELDS) {
    const key = f.keys.find((k) => obj[k] !== undefined && obj[k] !== null);
    if (!key) continue;
    const v = obj[key];
    out.push({ label: f.label, unit: f.unit, value: typeof v === 'number' ? v.toFixed(f.decimals) : String(v) });
  }
  return out;
}

const timeOf = (iso: string) => new Date(iso).toLocaleTimeString('en-GB');
const ageText = (iso: string | undefined, now: number) => {
  if (!iso) return '—';
  const s = Math.max(0, Math.round((now - new Date(iso).getTime()) / 1000));
  return s < 60 ? `${s}s ago` : s < 3600 ? `${Math.floor(s / 60)}m ${s % 60}s ago` : `${Math.floor(s / 3600)}h ago`;
};

export default function LiveFeed() {
  const { getMachine } = usePlant();
  const [entries, setEntries] = useState<IngestLogEntry[]>([]);
  const [accepted, setAccepted] = useState(0);
  const [rejected, setRejected] = useState(0);
  const [connected, setConnected] = useState<boolean | null>(null);
  const [paused, setPaused] = useState(false);
  const [now, setNow] = useState(Date.now());
  const lastSeq = useRef(0);
  const pausedRef = useRef(false);
  pausedRef.current = paused;

  // Ask the backend for packets newer than the last one we have, every 1.5 s.
  useEffect(() => {
    let cancelled = false;
    const poll = async () => {
      const page = await api.ingestLog(lastSeq.current);
      if (cancelled) return;
      if (!page) { setConnected(false); return; }
      setConnected(true);
      setAccepted(page.totalAccepted);
      setRejected(page.totalRejected);
      if (page.latestSeq < lastSeq.current) {
        // Sequence went backwards: the backend restarted and its log started over.
        lastSeq.current = 0;
        setEntries([]);
        return;
      }
      if (pausedRef.current || page.entries.length === 0) return;
      lastSeq.current = page.latestSeq;
      setEntries((prev) => [...prev, ...page.entries].slice(-MAX_SHOWN));
    };
    poll();
    const timer = setInterval(poll, 1500);
    return () => { cancelled = true; clearInterval(timer); };
  }, []);

  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);

  const newestFirst = [...entries].reverse();
  const lastAccepted = newestFirst.find((e) => e.ok);
  const lastAny = newestFirst[0];
  const latestValues = lastAccepted ? extract(lastAccepted.raw) : [];
  const machine = lastAccepted?.machineId ? getMachine(lastAccepted.machineId) : undefined;

  const stats = [
    { label: 'Backend', value: connected === null ? 'Checking…' : connected ? 'Connected' : 'Unreachable', tone: connected ? 'text-ok' : connected === false ? 'text-crit' : 'text-muted' },
    { label: 'Packets accepted', value: String(accepted), tone: 'text-ok' },
    { label: 'Packets rejected', value: String(rejected), tone: rejected ? 'text-crit' : 'text-muted' },
    { label: 'Last packet', value: ageText(lastAny?.receivedAt, now), tone: 'text-ink' },
  ];

  return (
    <>
      <PageHeader title="Live Feed" sub="Every packet your ESP32 sends to the backend, as it arrives — including rejected ones."
        actions={<>
          {connected && <LiveBadge />}
          <Button size="sm" onClick={() => setPaused((p) => !p)}>{paused ? <Play size={14} /> : <Pause size={14} />}{paused ? 'Resume' : 'Pause'}</Button>
          <Button size="sm" variant="ghost" onClick={() => setEntries([])}><Trash2 size={14} />Clear view</Button>
        </>} />

      {connected === false && (
        <div className="mb-4">
          <ErrorNote>
            Can’t reach the backend. Start it, then set its address in <Link to="/settings" className="underline">Settings → API configuration</Link> (Admin) or in a <code className="num">.env</code> file as <code className="num">VITE_API_URL=http://localhost:8080</code>, and reload.
          </ErrorNote>
        </div>
      )}

      <section className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4" aria-label="Feed status">
        {stats.map((s) => (
          <Card key={s.label} className="p-4"><div className="label">{s.label}</div><div className={cn('num mt-1 font-display text-2xl font-semibold leading-none', s.tone)}>{s.value}</div></Card>
        ))}
      </section>

      {lastAccepted && (
        <Panel title="Latest reading received" className="mb-4"
          action={<span className="text-xs text-muted">{machine ? machine.name : `Machine ${lastAccepted.machineId}`} · {lastAccepted.deviceId} · {timeOf(lastAccepted.receivedAt)}</span>}>
          {latestValues.length ? (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 xl:grid-cols-8">
              {latestValues.map((v) => (
                <div key={v.label} className="rounded border border-line bg-raised p-3">
                  <div className="label">{v.label}</div>
                  <div className="num mt-1 text-xl font-medium">{v.value}<span className="ml-1 text-xs text-muted">{v.unit}</span></div>
                </div>
              ))}
            </div>
          ) : <p className="text-sm text-muted">The last packet had none of the fields this page knows how to show — see its raw JSON below.</p>}
          <p className="mt-3 text-xs text-muted">These same values are applied to the machine, so they also appear on the <Link to={`/machines/${lastAccepted.machineId}`} className="text-info underline">machine page</Link> and the dashboard.</p>
        </Panel>
      )}

      <Panel title={`Incoming packets${paused ? ' (paused)' : ''}`} pad={false}>
        {newestFirst.length === 0 ? (
          <div className="p-4">
            <Empty title={connected ? 'Waiting for the ESP32…' : 'No packets yet'}
              text="When the ESP32 posts to /api/ingest/readings, each packet shows up here within a couple of seconds. If nothing appears, check Wi-Fi, the server address, and that DEVICE_API_KEY matches a registered device — a wrong key is still logged here, as a rejected packet." />
          </div>
        ) : (
          <ul className="divide-y divide-line">
            {newestFirst.map((e) => {
              const values = extract(e.raw);
              const m = e.machineId ? getMachine(e.machineId) : undefined;
              return (
                <li key={e.seq} className="px-4 py-3 text-sm">
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                    <span className="num text-xs text-muted">{timeOf(e.receivedAt)}</span>
                    <span className={cn('rounded border px-2 py-0.5 text-xs font-semibold', e.ok ? 'border-ok/40 bg-ok/10 text-ok' : 'border-crit/40 bg-crit/10 text-crit')}>
                      {e.ok ? 'ACCEPTED' : 'REJECTED'} · {e.status}
                    </span>
                    {e.ok
                      ? <span>{e.deviceId} → <b>{m ? m.name : `machine ${e.machineId}`}</b></span>
                      : <span className="text-crit">{e.message}</span>}
                  </div>
                  {values.length > 0 && (
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {values.map((v) => (
                        <span key={v.label} className="num rounded border border-line bg-raised px-2 py-0.5 text-xs">
                          <span className="text-muted">{v.label} </span>{v.value}{v.unit && ` ${v.unit}`}
                        </span>
                      ))}
                    </div>
                  )}
                  <details className="mt-2">
                    <summary className="cursor-pointer text-xs text-info">Raw JSON as received</summary>
                    <pre className="num mt-1 overflow-x-auto rounded border border-line bg-raised p-2 text-xs">{prettyRaw(e.raw)}</pre>
                  </details>
                </li>
              );
            })}
          </ul>
        )}
      </Panel>
    </>
  );
}

function prettyRaw(raw: string): string {
  const obj = parseRaw(raw);
  return obj ? JSON.stringify(obj, null, 2) : raw || '(empty body)';
}
