"use client";

import { useEffect, useState } from "react";
import { Plus, Trash2, ChevronDown, ChevronUp } from "lucide-react";
import { adminApi, type AdminRole } from "../../../lib/api";

export default function RolesPage() {
  const [roles, setRoles] = useState<AdminRole[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [denyLists, setDenyLists] = useState<Record<string, string[]>>({});
  const [predicates, setPredicates] = useState<{ iri: string; local_name: string }[]>([]);
  const [showCreate, setShowCreate] = useState(false);

  async function load() {
    setLoading(true);
    try {
      const [r, p] = await Promise.all([adminApi.listRoles(), adminApi.listPredicates()]);
      setRoles(r);
      setPredicates(p);
    } catch (e) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { load(); }, []);

  async function toggleExpand(roleId: string) {
    if (expanded === roleId) {
      setExpanded(null);
      return;
    }
    setExpanded(roleId);
    if (!denyLists[roleId]) {
      const list = await adminApi.getDenyList(roleId);
      setDenyLists((prev) => ({ ...prev, [roleId]: list }));
    }
  }

  async function handleTogglePredicate(roleId: string, iri: string) {
    const current = denyLists[roleId] ?? [];
    const next = current.includes(iri)
      ? current.filter((x) => x !== iri)
      : [...current, iri];
    await adminApi.setDenyList(roleId, next);
    setDenyLists((prev) => ({ ...prev, [roleId]: next }));
  }

  async function handleDelete(id: string) {
    if (!confirm(`删除角色 ${id}？`)) return;
    await adminApi.deleteRole(id);
    load();
  }

  if (loading) return <div className="text-sm opacity-50">加载中…</div>;
  if (error) return <div className="text-sm text-red-400">{error}</div>;

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-lg font-semibold">角色权限</h1>
        <button
          onClick={() => setShowCreate(true)}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-medium"
          style={{ background: "#3b82f6", color: "#fff", boxShadow: "0 0 14px rgba(59,130,246,0.5)" }}
        >
          <Plus size={13} /> 新建角色
        </button>
      </div>

      <div className="space-y-2">
        {roles.map((role) => (
          <div
            key={role.id}
            className="rounded-lg overflow-hidden"
            style={{ border: "1px solid var(--border)", background: "var(--bg-surface)" }}
          >
            {/* role header */}
            <div
              className="flex items-center justify-between px-4 py-3 cursor-pointer hover:bg-white/5 transition-colors"
              onClick={() => toggleExpand(role.id)}
            >
              <div className="flex items-center gap-3">
                <span className="font-medium text-sm">{role.role_name}</span>
                <span
                  className="px-2 py-0.5 rounded text-xs"
                  style={{
                    background: "var(--bg-elevated)",
                    color: role.scope_mode === "all_predicates" ? "var(--accent)" : "var(--text-muted)",
                  }}
                >
                  {role.scope_mode}
                </span>
                {role.description && (
                  <span className="text-xs opacity-50">{role.description}</span>
                )}
              </div>
              <div className="flex items-center gap-2">
                <button
                  onClick={(e) => { e.stopPropagation(); handleDelete(role.id); }}
                  className="opacity-40 hover:opacity-100 hover:text-red-400 transition-all"
                >
                  <Trash2 size={14} />
                </button>
                {expanded === role.id ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
              </div>
            </div>

            {/* deny list editor */}
            {expanded === role.id && role.scope_mode === "deny_list" && (
              <div
                className="px-4 pb-4 pt-2 border-t"
                style={{ borderColor: "var(--border)" }}
              >
                <p className="text-xs opacity-50 mb-3">字段黑名单（勾选 = 脱敏）</p>
                <div className="grid grid-cols-2 gap-1.5 max-h-48 overflow-y-auto">
                  {predicates.map((p) => {
                    const checked = (denyLists[role.id] ?? []).includes(p.iri);
                    return (
                      <label
                        key={p.iri}
                        className="flex items-center gap-2 px-2 py-1.5 rounded cursor-pointer hover:bg-white/5 transition-colors"
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => handleTogglePredicate(role.id, p.iri)}
                          className="accent-[var(--accent)]"
                        />
                        <span className="text-xs font-mono truncate" title={p.iri}>
                          {p.local_name}
                        </span>
                      </label>
                    );
                  })}
                  {predicates.length === 0 && (
                    <p className="text-xs opacity-40 col-span-2">TBox 未加载，无法列出属性</p>
                  )}
                </div>
              </div>
            )}

            {expanded === role.id && role.scope_mode === "all_predicates" && (
              <div
                className="px-4 pb-3 pt-2 border-t text-xs opacity-50"
                style={{ borderColor: "var(--border)" }}
              >
                all_predicates 模式：所有字段均可见，无需配置黑名单
              </div>
            )}
          </div>
        ))}
      </div>

      {showCreate && (
        <CreateRoleModal
          onClose={() => setShowCreate(false)}
          onCreated={() => { setShowCreate(false); load(); }}
        />
      )}
    </div>
  );
}

function CreateRoleModal({
  onClose,
  onCreated,
}: {
  onClose: () => void;
  onCreated: () => void;
}) {
  const [form, setForm] = useState({ id: "role_" + Date.now().toString().slice(-6), role_name: "", scope_mode: "deny_list", description: "" });
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function handleSubmit() {
    setSaving(true);
    setErr(null);
    try {
      await adminApi.createRole(form);
      onCreated();
    } catch (e) {
      setErr(String(e));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50">
      <div
        className="rounded-lg p-6 w-96 space-y-4"
        style={{ background: "var(--bg-surface)", border: "1px solid var(--border)" }}
      >
        <h2 className="font-semibold">新建角色</h2>
        {(["role_name", "description"] as const).map((field) => (
          <div key={field} className="space-y-1">
            <label className="text-xs opacity-60">{field}</label>
            <input
              value={form[field]}
              onChange={(e) => setForm({ ...form, [field]: e.target.value })}
              className="w-full px-3 py-2 rounded text-sm"
              style={{
                background: "var(--bg-elevated)",
                border: "1px solid var(--border)",
                color: "var(--text-primary)",
              }}
            />
          </div>
        ))}
        <div className="space-y-1">
          <label className="text-xs opacity-60">scope_mode</label>
          <select
            value={form.scope_mode}
            onChange={(e) => setForm({ ...form, scope_mode: e.target.value })}
            className="w-full px-3 py-2 rounded text-sm"
            style={{
              background: "var(--bg-elevated)",
              border: "1px solid var(--border)",
              color: "var(--text-primary)",
            }}
          >
            <option value="deny_list">deny_list</option>
            <option value="all_predicates">all_predicates</option>
          </select>
        </div>
        {err && <p className="text-xs text-red-400">{err}</p>}
        <div className="flex gap-2 justify-end">
          <button
            onClick={onClose}
            className="px-3 py-1.5 rounded text-sm"
            style={{ background: "var(--bg-elevated)" }}
          >
            取消
          </button>
          <button
            onClick={handleSubmit}
            disabled={saving || !form.id || !form.role_name}
            className="px-3 py-1.5 rounded text-sm font-medium"
            style={{ background: "#3b82f6", color: "#fff" }}
          >
            {saving ? "保存中…" : "创建"}
          </button>
        </div>
      </div>
    </div>
  );
}
