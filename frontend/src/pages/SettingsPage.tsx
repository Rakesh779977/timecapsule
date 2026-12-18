import React, { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { KeyRound, Plus, ShieldCheck, Trash2 } from 'lucide-react';
import { api } from '../services/apiClient';
import { CopyButton } from '../components/CopyButton';
import { useToast } from '../hooks/useToast';

export function SettingsPage() {
  const queryClient = useQueryClient();
  const { pushToast } = useToast();

  const { data: projects, isLoading } = useQuery({
    queryKey: ['projects'],
    queryFn: api.listProjects,
  });

  const [selectedProjectId, setSelectedProjectId] = useState('');
  const [newProjectName, setNewProjectName] = useState('');
  const [newKeyName, setNewKeyName] = useState('production-sdk');
  const [revealedRawKey, setRevealedRawKey] = useState<string | null>(null);

  const [captureReqBody, setCaptureReqBody] = useState(true);
  const [captureRespBody, setCaptureRespBody] = useState(true);
  const [maxPayloadBytes, setMaxPayloadBytes] = useState(262144);
  const [redactedFieldsText, setRedactedFieldsText] = useState(
    'password, token, secret, api_key, card_number, cvv',
  );
  const [retentionDays, setRetentionDays] = useState(30);

  useEffect(() => {
    if (!selectedProjectId && projects?.length) {
      setSelectedProjectId(projects[0].id);
    }
  }, [selectedProjectId, projects]);

  const activeProject = projects?.find((p) => p.id === selectedProjectId) || null;

  useEffect(() => {
    if (activeProject) {
      setCaptureReqBody(activeProject.capture_config?.capture_request_body ?? true);
      setCaptureRespBody(activeProject.capture_config?.capture_response_body ?? true);
      setMaxPayloadBytes(activeProject.capture_config?.max_payload_bytes ?? 262144);
      setRedactedFieldsText(
        (activeProject.capture_config?.redacted_fields || []).join(', '),
      );
      setRetentionDays(activeProject.retention_days);
    }
  }, [activeProject]);

  const { data: apiKeys } = useQuery({
    queryKey: ['api-keys', selectedProjectId],
    queryFn: () => api.listApiKeys(selectedProjectId),
    enabled: Boolean(selectedProjectId),
  });

  const createProject = useMutation({
    mutationFn: (e: React.FormEvent) => {
      e.preventDefault();
      return api.createProject({ name: newProjectName });
    },
    onSuccess: (proj) => {
      setNewProjectName('');
      setSelectedProjectId(proj.id);
      pushToast({ type: 'success', title: `Project '${proj.name}' created` });
      void queryClient.invalidateQueries({ queryKey: ['projects'] });
    },
    onError: (err: Error) => {
      pushToast({ type: 'error', title: 'Could not create project', message: err.message });
    },
  });

  const saveConfig = useMutation({
    mutationFn: () =>
      api.updateProject(selectedProjectId, {
        retention_days: retentionDays,
        capture_config: {
          capture_request_body: captureReqBody,
          capture_response_body: captureRespBody,
          max_payload_bytes: maxPayloadBytes,
          redacted_fields: redactedFieldsText
            .split(',')
            .map((s) => s.trim())
            .filter(Boolean),
        },
      }),
    onSuccess: () => {
      pushToast({ type: 'success', title: 'Project settings updated' });
      void queryClient.invalidateQueries({ queryKey: ['projects'] });
    },
    onError: (err: Error) => {
      pushToast({ type: 'error', title: 'Update failed', message: err.message });
    },
  });

  const createKey = useMutation({
    mutationFn: () => api.createApiKey(selectedProjectId, newKeyName),
    onSuccess: (created) => {
      setRevealedRawKey(created.raw_key);
      pushToast({
        type: 'success',
        title: 'API key generated',
        message: 'Copy your key now—it will not be displayed again.',
      });
      void queryClient.invalidateQueries({ queryKey: ['api-keys', selectedProjectId] });
    },
    onError: (err: Error) => {
      pushToast({ type: 'error', title: 'Key generation failed', message: err.message });
    },
  });

  const revokeKey = useMutation({
    mutationFn: (keyId: string) => api.revokeApiKey(selectedProjectId, keyId),
    onSuccess: () => {
      pushToast({ type: 'info', title: 'API key revoked' });
      void queryClient.invalidateQueries({ queryKey: ['api-keys', selectedProjectId] });
    },
  });

  const purgeMutation = useMutation({
    mutationFn: () => api.purgeExpiredTraces(selectedProjectId),
    onSuccess: (res) => {
      pushToast({
        type: 'info',
        title: 'Retention purge completed',
        message: `Deleted ${res.deleted_traces} expired trace(s).`,
      });
      void queryClient.invalidateQueries({ queryKey: ['traces'] });
      void queryClient.invalidateQueries({ queryKey: ['dashboard-metrics'] });
    },
  });

  if (isLoading) {
    return <div className="h-48 rounded-xl bg-[#11151e] animate-pulse" />;
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-semibold text-slate-100">Project & Security Settings</h1>
        <p className="text-xs text-slate-400 mt-0.5">
          Manage ingestion API keys, payload capture limits, redaction rules, and retention policies.
        </p>
      </div>

      {/* Project Selection / Creation */}
      <div className="rounded-xl border border-[#242b3a] bg-[#11151e] p-5 grid md:grid-cols-2 gap-4 items-end">
        <div>
          <label htmlFor="active-project" className="block text-xs text-slate-400 mb-1.5">
            Active Project
          </label>
          <select
            id="active-project"
            value={selectedProjectId}
            onChange={(e) => setSelectedProjectId(e.target.value)}
            className="w-full rounded-lg border border-[#242b3a] bg-[#090b10] px-3 py-2 text-sm text-slate-100"
          >
            {!projects?.length && <option value="">No projects yet</option>}
            {projects?.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </div>

        <form onSubmit={createProject.mutate} className="flex gap-2">
          <input
            type="text"
            required
            placeholder="New project name..."
            value={newProjectName}
            onChange={(e) => setNewProjectName(e.target.value)}
            className="flex-1 rounded-lg border border-[#242b3a] bg-[#090b10] px-3 py-2 text-sm text-slate-100"
          />
          <button
            type="submit"
            disabled={createProject.isPending}
            className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 px-3.5 py-2 text-xs font-semibold text-slate-950 hover:bg-cyan-400"
          >
            <Plus className="h-3.5 w-3.5" /> Create
          </button>
        </form>
      </div>

      {activeProject && (
        <div className="grid lg:grid-cols-12 gap-5">
          {/* Capture & Redaction */}
          <div className="lg:col-span-6 rounded-xl border border-[#242b3a] bg-[#11151e] p-5 space-y-4">
            <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-cyan-400" />
              <span>Capture, Redaction & Retention</span>
            </h2>

            <div className="space-y-2.5 text-xs">
              <label className="flex items-center gap-2 text-slate-200">
                <input
                  type="checkbox"
                  checked={captureReqBody}
                  onChange={(e) => setCaptureReqBody(e.target.checked)}
                />
                <span>Capture inbound request bodies (opt-in)</span>
              </label>
              <label className="flex items-center gap-2 text-slate-200">
                <input
                  type="checkbox"
                  checked={captureRespBody}
                  onChange={(e) => setCaptureRespBody(e.target.checked)}
                />
                <span>Capture response bodies (opt-in)</span>
              </label>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label htmlFor="max-bytes" className="block text-xs text-slate-400 mb-1">
                  Max Payload Bytes
                </label>
                <input
                  id="max-bytes"
                  type="number"
                  min={1024}
                  value={maxPayloadBytes}
                  onChange={(e) => setMaxPayloadBytes(Number(e.target.value))}
                  className="w-full rounded-lg border border-[#242b3a] bg-[#090b10] px-3 py-1.5 text-xs font-mono text-slate-100"
                />
              </div>
              <div>
                <label htmlFor="retention" className="block text-xs text-slate-400 mb-1">
                  Retention Days
                </label>
                <input
                  id="retention"
                  type="number"
                  min={1}
                  max={3650}
                  value={retentionDays}
                  onChange={(e) => setRetentionDays(Number(e.target.value))}
                  className="w-full rounded-lg border border-[#242b3a] bg-[#090b10] px-3 py-1.5 text-xs font-mono text-slate-100"
                />
              </div>
            </div>

            <div>
              <label htmlFor="redacted-fields" className="block text-xs text-slate-400 mb-1">
                Redacted JSON Field Names (comma-separated)
              </label>
              <input
                id="redacted-fields"
                type="text"
                value={redactedFieldsText}
                onChange={(e) => setRedactedFieldsText(e.target.value)}
                className="w-full rounded-lg border border-[#242b3a] bg-[#090b10] px-3 py-1.5 text-xs font-mono text-slate-100"
              />
            </div>

            <div className="flex items-center justify-between pt-2">
              <button
                type="button"
                onClick={() => purgeMutation.mutate()}
                className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-1.5 text-xs text-rose-300 hover:bg-rose-500/20"
              >
                Purge Expired Traces
              </button>
              <button
                type="button"
                disabled={saveConfig.isPending}
                onClick={() => saveConfig.mutate()}
                className="rounded-lg bg-cyan-500 px-4 py-1.5 text-xs font-semibold text-slate-950 hover:bg-cyan-400"
              >
                Save Settings
              </button>
            </div>
          </div>

          {/* API Key Management */}
          <div className="lg:col-span-6 rounded-xl border border-[#242b3a] bg-[#11151e] p-5 space-y-4">
            <h2 className="text-sm font-semibold text-slate-100 flex items-center gap-2">
              <KeyRound className="h-4 w-4 text-cyan-400" />
              <span>Ingestion API Keys</span>
            </h2>

            <div className="flex gap-2">
              <input
                type="text"
                value={newKeyName}
                onChange={(e) => setNewKeyName(e.target.value)}
                placeholder="Key name (e.g. checkout-prod)"
                className="flex-1 rounded-lg border border-[#242b3a] bg-[#090b10] px-3 py-1.5 text-xs text-slate-100"
              />
              <button
                type="button"
                disabled={createKey.isPending || !newKeyName.trim()}
                onClick={() => createKey.mutate()}
                className="rounded-lg bg-cyan-500 px-3.5 py-1.5 text-xs font-semibold text-slate-950 hover:bg-cyan-400"
              >
                Generate Key
              </button>
            </div>

            {revealedRawKey && (
              <div className="rounded-lg border border-emerald-500/40 bg-emerald-950/25 p-3 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-medium text-emerald-300">
                    Copy your new API key (shown once only):
                  </span>
                  <CopyButton value={revealedRawKey} label="Copy Key" />
                </div>
                <code className="block font-mono text-xs text-slate-100 break-all bg-[#090b10] p-2 rounded">
                  {revealedRawKey}
                </code>
              </div>
            )}

            <div className="divide-y divide-[#1b2130] border border-[#1f2636] rounded-lg bg-[#0b0e14]">
              {!apiKeys?.length ? (
                <p className="p-4 text-xs text-slate-500">No API keys created for this project.</p>
              ) : (
                apiKeys.map((k) => (
                  <div key={k.id} className="px-3.5 py-2.5 flex items-center justify-between text-xs">
                    <div>
                      <p className="font-medium text-slate-200">{k.name}</p>
                      <p className="font-mono text-[11px] text-slate-500">
                        {k.key_prefix} • {k.revoked_at ? 'REVOKED' : 'Active'}
                      </p>
                    </div>
                    {!k.revoked_at && (
                      <button
                        type="button"
                        onClick={() => revokeKey.mutate(k.id)}
                        className="text-rose-400 hover:text-rose-300 p-1"
                        title="Revoke key"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}

      {/* SDK Integration Instructions */}
      <div className="rounded-xl border border-[#242b3a] bg-[#11151e] p-5 space-y-3">
        <h2 className="text-sm font-semibold text-slate-100">SDK Integration Snippet</h2>
        <p className="text-xs text-slate-400">
          Ensure you obtain proper authorization before recording production traffic. Sensitive
          headers (<code className="text-slate-300">Authorization</code>,{' '}
          <code className="text-slate-300">Cookie</code>) are redacted by default.
        </p>
        <pre className="rounded-lg border border-[#1f2636] bg-[#090b10] p-4 text-xs font-mono text-slate-200 overflow-x-auto">
{`pip install -e sdk/python

from fastapi import FastAPI
from timecapsule import TimeCapsule
from timecapsule.transport import TimeCapsuleTransport
import httpx

app = FastAPI()
capsule = TimeCapsule(
    service_name="checkout-service",
    api_url="${(import.meta.env.VITE_API_BASE_URL as string | undefined) || 'http://localhost:8000'}",
    api_key="<YOUR_PROJECT_API_KEY>",
    capture_request_body=True,
    capture_response_body=True,
)
capsule.instrument(app)

client = httpx.AsyncClient(transport=TimeCapsuleTransport(base_transport=httpx.AsyncHTTPTransport()))`}
        </pre>
      </div>
    </div>
  );
}
