"use client";

import { useEffect, useState } from "react";
import { Plus, Trash2, UserPlus, Building2, X } from "lucide-react";
import { adminApi, type AdminUser, type AdminRole, type AdminDept } from "../../../lib/api";

export default function UsersPage() {
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [roles, setRoles] = useState<AdminRole[]>([]);
  const [depts, setDepts] = useState<AdminDept[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showCreate, setShowCreate] = useState(false);

  // 分配角色
  const [assignRoleTarget, setAssignRoleTarget] = useState<AdminUser | null>(null);
  const [assignRoleId, setAssignRoleId] = useState("");

  // 分配部门
  const [assignDeptTarget, setAssignDeptTarget] = useState<AdminUser | null>(null);
  const [assignDeptId, setAssignDeptId] = useState("");

  async function load() {
    setLoading(true);
    try {
      const [u, r, d] = await Promise.all([
        adminApi.listAdminUsers(),
        adminApi.listRoles(),
        adminApi.listDepts(),
      ]);
      setUsers(u);
      setRoles(r);
      setDepts(d);
    } catch (e) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { load(); }, []);

  async function handleDelete(username: string) {
    if (!confirm(`删除用户 ${username}？`)) return;
    await adminApi.deleteAdminUser(username);
    load();
  }

  async function handleAssignRole() {
    if (!assignRoleTarget || !assignRoleId) return;
    await adminApi.assignRole(assignRoleTarget.username, assignRoleId);
    setAssignRoleTarget(null);
    setAssignRoleId("");
    load();
  }

  async function handleRemoveRole(username: string, roleId: string) {
    await adminApi.removeRole(username, roleId);
    load();
  }

  async function handleAssignDept() {
    if (!assignDeptTarget || !assignDeptId) return;
    await adminApi.assignDept(assignDeptTarget.username, assignDeptId);
    setAssignDeptTarget(null);
    setAssignDeptId("");
    load();
  }

  async function handleRemoveDept(username: string, deptId: string) {
    await adminApi.removeDept(username, deptId);
    load();
  }

  // dept id → name 映射
  const deptMap = Object.fromEntries(depts.map((d) => [d.id, d.dept_name]));

  if (loading) return <div className="text-sm opacity-50">加载中…</div>;
  if (error) return <div className="text-sm text-red-400">{error}</div>;

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-lg font-semibold">用户管理</h1>
        <button
          onClick={() => setShowCreate(true)}
          className="flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-medium"
          style={{ background: "#3b82f6", color: "#fff", boxShadow: "0 0 14px rgba(59,130,246,0.5)" }}
        >
          <Plus size={13} /> 新建用户
        </button>
      </div>

      <table className="w-full text-sm border-collapse">
        <thead>
          <tr style={{ borderBottom: "1px solid var(--border)", color: "var(--text-muted)" }}>
            <th className="text-left py-2 pr-4 font-medium">用户名</th>
            <th className="text-left py-2 pr-4 font-medium">显示名</th>
            <th className="text-left py-2 pr-4 font-medium">角色</th>
            <th className="text-left py-2 pr-4 font-medium">所属部门</th>
            <th className="text-left py-2 pr-4 font-medium">默认</th>
            <th className="text-left py-2 font-medium">操作</th>
          </tr>
        </thead>
        <tbody>
          {users.map((u) => (
            <tr
              key={u.username}
              style={{ borderBottom: "1px solid var(--border)" }}
              className="hover:bg-white/5 transition-colors"
            >
              <td className="py-2 pr-4 font-mono text-xs">{u.username}</td>
              <td className="py-2 pr-4">
                <span
                  className="inline-flex items-center justify-center w-6 h-6 rounded-full text-xs font-bold mr-2"
                  style={{ background: "var(--accent)", color: "#000" }}
                >
                  {u.initial_char}
                </span>
                {u.display_name}
              </td>

              {/* 角色列 */}
              <td className="py-2 pr-4">
                <div className="flex flex-wrap gap-1">
                  {u.roles.map((r) => (
                    <span
                      key={r}
                      className="flex items-center gap-1 px-2 py-0.5 rounded-full text-xs"
                      style={{ background: "var(--bg-elevated)", color: "var(--text-secondary)" }}
                    >
                      {roles.find((ro) => ro.id === r)?.role_name ?? r}
                      <button
                        onClick={() => handleRemoveRole(u.username, r)}
                        className="opacity-50 hover:opacity-100"
                      >
                        <X size={10} />
                      </button>
                    </span>
                  ))}
                  <button
                    onClick={() => setAssignRoleTarget(u)}
                    className="px-2 py-0.5 rounded-full text-xs opacity-50 hover:opacity-100 transition-opacity"
                    style={{ border: "1px dashed var(--border)" }}
                    title="分配角色"
                  >
                    <UserPlus size={10} />
                  </button>
                </div>
              </td>

              {/* 部门列 */}
              <td className="py-2 pr-4">
                <div className="flex flex-wrap gap-1">
                  {u.depts.map((d) => (
                    <span
                      key={d}
                      className="flex items-center gap-1 px-2 py-0.5 rounded-full text-xs"
                      style={{ background: "rgba(77,214,255,0.08)", color: "#4DD6FF" }}
                    >
                      {deptMap[d] ?? d}
                      <button
                        onClick={() => handleRemoveDept(u.username, d)}
                        className="opacity-50 hover:opacity-100"
                      >
                        <X size={10} />
                      </button>
                    </span>
                  ))}
                  <button
                    onClick={() => setAssignDeptTarget(u)}
                    className="px-2 py-0.5 rounded-full text-xs opacity-50 hover:opacity-100 transition-opacity"
                    style={{ border: "1px dashed var(--border)" }}
                    title="分配部门"
                  >
                    <Building2 size={10} />
                  </button>
                </div>
              </td>

              <td className="py-2 pr-4">
                {u.is_default && (
                  <span
                    className="px-2 py-0.5 rounded text-xs"
                    style={{ background: "var(--bg-elevated)", color: "var(--accent)" }}
                  >
                    默认
                  </span>
                )}
              </td>
              <td className="py-2">
                <button
                  onClick={() => handleDelete(u.username)}
                  className="opacity-40 hover:opacity-100 hover:text-red-400 transition-all"
                >
                  <Trash2 size={14} />
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      {/* 分配角色弹窗 */}
      {assignRoleTarget && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50">
          <div
            className="rounded-lg p-6 w-80 space-y-4"
            style={{ background: "var(--bg-surface)", border: "1px solid var(--border)" }}
          >
            <h2 className="font-semibold">为 {assignRoleTarget.display_name} 分配角色</h2>
            <select
              value={assignRoleId}
              onChange={(e) => setAssignRoleId(e.target.value)}
              className="w-full px-3 py-2 rounded text-sm"
              style={{
                background: "var(--bg-elevated)",
                border: "1px solid var(--border)",
                color: "var(--text-primary)",
              }}
            >
              <option value="">选择角色…</option>
              {roles
                .filter((r) => !assignRoleTarget.roles.includes(r.id))
                .map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.role_name}
                  </option>
                ))}
            </select>
            <div className="flex gap-2 justify-end">
              <button
                onClick={() => { setAssignRoleTarget(null); setAssignRoleId(""); }}
                className="px-3 py-1.5 rounded text-sm"
                style={{ background: "var(--bg-elevated)" }}
              >
                取消
              </button>
              <button
                onClick={handleAssignRole}
                disabled={!assignRoleId}
                className="px-3 py-1.5 rounded text-sm font-medium"
                style={{ background: "#3b82f6", color: "#fff" }}
              >
                确认
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 分配部门弹窗 */}
      {assignDeptTarget && (
        <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50">
          <div
            className="rounded-lg p-6 w-80 space-y-4"
            style={{ background: "var(--bg-surface)", border: "1px solid var(--border)" }}
          >
            <h2 className="font-semibold">为 {assignDeptTarget.display_name} 分配部门</h2>
            <select
              value={assignDeptId}
              onChange={(e) => setAssignDeptId(e.target.value)}
              className="w-full px-3 py-2 rounded text-sm"
              style={{
                background: "var(--bg-elevated)",
                border: "1px solid var(--border)",
                color: "var(--text-primary)",
              }}
            >
              <option value="">选择部门…</option>
              {depts
                .filter((d) => !assignDeptTarget.depts.includes(d.id))
                .map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.dept_name}
                  </option>
                ))}
            </select>
            <div className="flex gap-2 justify-end">
              <button
                onClick={() => { setAssignDeptTarget(null); setAssignDeptId(""); }}
                className="px-3 py-1.5 rounded text-sm"
                style={{ background: "var(--bg-elevated)" }}
              >
                取消
              </button>
              <button
                onClick={handleAssignDept}
                disabled={!assignDeptId}
                className="px-3 py-1.5 rounded text-sm font-medium"
                style={{ background: "#3b82f6", color: "#fff" }}
              >
                确认
              </button>
            </div>
          </div>
        </div>
      )}

      {/* 新建用户弹窗 */}
      {showCreate && (
        <CreateUserModal
          onClose={() => setShowCreate(false)}
          onCreated={() => { setShowCreate(false); load(); }}
        />
      )}
    </div>
  );
}

function CreateUserModal({
  onClose,
  onCreated,
}: {
  onClose: () => void;
  onCreated: () => void;
}) {
  const [form, setForm] = useState({
    username: "",
    display_name: "",
    initial_char: "",
    description: "",
    agent_iri: "",
    is_default: false,
  });
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function handleSubmit() {
    setSaving(true);
    setErr(null);
    try {
      await adminApi.createAdminUser(form);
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
        <h2 className="font-semibold">新建用户</h2>
        {(["username", "display_name", "initial_char", "description", "agent_iri"] as const).map(
          (field) => (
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
          )
        )}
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
            disabled={saving || !form.username}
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
