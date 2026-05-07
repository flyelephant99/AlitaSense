"use client";

import { useEffect, useState } from "react";
import { Plus, Trash2, ChevronRight } from "lucide-react";
import { adminApi, type AdminDept } from "../../../lib/api";

function buildTree(depts: AdminDept[]): (AdminDept & { children: AdminDept[] })[] {
  const map = new Map<string, AdminDept & { children: AdminDept[] }>();
  depts.forEach((d) => map.set(d.id, { ...d, children: [] }));
  const roots: (AdminDept & { children: AdminDept[] })[] = [];
  map.forEach((node) => {
    if (node.parent_dept_id && map.has(node.parent_dept_id)) {
      map.get(node.parent_dept_id)!.children.push(node);
    } else {
      roots.push(node);
    }
  });
  return roots;
}

function DeptNode({
  node,
  depth,
  onDelete,
}: {
  node: AdminDept & { children: AdminDept[] };
  depth: number;
  onDelete: (id: string) => void;
}) {
  const [open, setOpen] = useState(depth < 2);
  return (
    <div>
      <div
        className="flex items-center gap-2 py-1.5 px-2 rounded hover:bg-white/5 transition-colors group"
        style={{ paddingLeft: `${depth * 20 + 8}px` }}
      >
        {node.children.length > 0 ? (
          <button onClick={() => setOpen(!open)} className="opacity-50 hover:opacity-100">
            <ChevronRight
              size={13}
              className={`transition-transform ${open ? "rotate-90" : ""}`}
            />
          </button>
        ) : (
          <span className="w-[13px]" />
        )}
        <span className="text-sm flex-1">{node.dept_name}</span>
        <span className="text-xs opacity-30 font-mono">{node.id}</span>
        {node.enterprise_id && (
          <span
            className="text-xs px-1.5 py-0.5 rounded opacity-60"
            style={{ background: "var(--bg-elevated)" }}
          >
            {node.enterprise_id}
          </span>
        )}
        <button
          onClick={() => onDelete(node.id)}
          className="opacity-0 group-hover:opacity-40 hover:!opacity-100 hover:text-red-400 transition-all"
        >
          <Trash2 size={13} />
        </button>
      </div>
      {open &&
        node.children.map((child) => (
          <DeptNode
            key={child.id}
            node={child as AdminDept & { children: AdminDept[] }}
            depth={depth + 1}
            onDelete={onDelete}
          />
        ))}
    </div>
  );
}

export default function DepartmentsPage() {
  const [depts, setDepts] = useState<AdminDept[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showCreate, setShowCreate] = useState(false);

  async function load() {
    setLoading(true);
    try {
      setDepts(await adminApi.listDepts());
    } catch (e) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { load(); }, []);

  async function handleDelete(id: string) {
    if (!confirm(`删除部门 ${id}？`)) return;
    await adminApi.deleteDept(id);
    load();
  }

  if (loading) return <div className="text-sm opacity-50">加载中…</div>;
  if (error) return <div className="text-sm text-red-400">{error}</div>;

  const tree = buildTree(depts);

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-lg font-semibold">部门管理</h1>
        <button
          onClick={() => setShowCreate(true)}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-medium"
          style={{ background: "#3b82f6", color: "#fff", boxShadow: "0 0 14px rgba(59,130,246,0.5)" }}
        >
          <Plus size={13} /> 新建部门
        </button>
      </div>

      <div
        className="rounded-lg p-2"
        style={{ border: "1px solid var(--border)", background: "var(--bg-surface)" }}
      >
        {tree.length === 0 ? (
          <p className="text-sm opacity-40 p-4 text-center">暂无部门数据</p>
        ) : (
          tree.map((node) => (
            <DeptNode key={node.id} node={node} depth={0} onDelete={handleDelete} />
          ))
        )}
      </div>

      {showCreate && (
        <CreateDeptModal
          depts={depts}
          onClose={() => setShowCreate(false)}
          onCreated={() => { setShowCreate(false); load(); }}
        />
      )}
    </div>
  );
}

function CreateDeptModal({
  depts,
  onClose,
  onCreated,
}: {
  depts: AdminDept[];
  onClose: () => void;
  onCreated: () => void;
}) {
  const [form, setForm] = useState<AdminDept>({
    id: "",
    dept_name: "",
    parent_dept_id: null,
    enterprise_id: null,
    description: null,
  });
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function handleSubmit() {
    setSaving(true);
    setErr(null);
    try {
      await adminApi.createDept(form);
      onCreated();
    } catch (e) {
      setErr(String(e));
    } finally {
      setSaving(false);
    }
  }

  const inputStyle = {
    background: "var(--bg-elevated)",
    border: "1px solid var(--border)",
    color: "var(--text-primary)",
  };

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50">
      <div
        className="rounded-lg p-6 w-96 space-y-4"
        style={{ background: "var(--bg-surface)", border: "1px solid var(--border)" }}
      >
        <h2 className="font-semibold">新建部门</h2>
        <div className="space-y-1">
          <label className="text-xs opacity-60">id</label>
          <input
            value={form.id}
            onChange={(e) => setForm({ ...form, id: e.target.value })}
            className="w-full px-3 py-2 rounded text-sm"
            style={inputStyle}
          />
        </div>
        <div className="space-y-1">
          <label className="text-xs opacity-60">dept_name</label>
          <input
            value={form.dept_name}
            onChange={(e) => setForm({ ...form, dept_name: e.target.value })}
            className="w-full px-3 py-2 rounded text-sm"
            style={inputStyle}
          />
        </div>
        <div className="space-y-1">
          <label className="text-xs opacity-60">上级部门（可选）</label>
          <select
            value={form.parent_dept_id ?? ""}
            onChange={(e) => setForm({ ...form, parent_dept_id: e.target.value || null })}
            className="w-full px-3 py-2 rounded text-sm"
            style={inputStyle}
          >
            <option value="">无（顶级部门）</option>
            {depts.map((d) => (
              <option key={d.id} value={d.id}>
                {d.dept_name} ({d.id})
              </option>
            ))}
          </select>
        </div>
        <div className="space-y-1">
          <label className="text-xs opacity-60">enterprise_id（可选）</label>
          <input
            value={form.enterprise_id ?? ""}
            onChange={(e) => setForm({ ...form, enterprise_id: e.target.value || null })}
            className="w-full px-3 py-2 rounded text-sm"
            style={inputStyle}
          />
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
            disabled={saving || !form.id || !form.dept_name}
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
