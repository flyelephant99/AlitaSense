"use client";

import { useState } from "react";
import { Plus, Trash2, GripVertical } from "lucide-react";
import type { AtomType, BodyAtom, AdminRole, AdminDept } from "../lib/api";

export type { AtomType, BodyAtom };

export interface SwrlRuleForm {
  rule_name: string;
  head_predicate: "canView" | "canEdit";
  body_json: BodyAtom[];
  enabled: boolean;
  description: string;
}

const ATOM_LABELS: Record<AtomType, string> = {
  hasRole: "hasRole(?user, ?role)",
  inDept: "inDept(?user, ?dept)",
  hasAttribute: "hasAttribute(?ent, ?attr)",
  greaterThan: "greaterThan(?attr, value)",
  lessThan: "lessThan(?attr, value)",
};

const ATOM_PLACEHOLDER: Record<AtomType, string> = {
  hasRole: "角色 ID，如 FinanceViewer",
  inDept: "部门 ID，如 dept_finance",
  hasAttribute: "属性 IRI，如 regist_capital",
  greaterThan: "阈值，如 1000000",
  lessThan: "阈值，如 500000",
};

const inputStyle = {
  background: "var(--bg-elevated)",
  border: "1px solid var(--border)",
  color: "var(--text-primary)",
};

export function SwrlEditor({
  initial,
  onSave,
  onCancel,
  saving,
  roles = [],
  depts = [],
}: {
  initial: SwrlRuleForm;
  onSave: (form: SwrlRuleForm) => void;
  onCancel: () => void;
  saving: boolean;
  roles?: AdminRole[];
  depts?: AdminDept[];
}) {
  const [form, setForm] = useState<SwrlRuleForm>(initial);

  function addAtom() {
    setForm({
      ...form,
      body_json: [...form.body_json, { type: "hasRole", value: "" }],
    });
  }

  function removeAtom(idx: number) {
    setForm({
      ...form,
      body_json: form.body_json.filter((_, i) => i !== idx),
    });
  }

  function updateAtom(idx: number, patch: Partial<BodyAtom>) {
    setForm({
      ...form,
      body_json: form.body_json.map((a, i) => (i === idx ? { ...a, ...patch } : a)),
    });
  }

  // 生成 SWRL 文本预览
  const swrlPreview = (() => {
    const bodyParts = form.body_json
      .filter((a) => a.value)
      .map((a) => {
        switch (a.type) {
          case "hasRole": return `hasRole(?user, ${a.value})`;
          case "inDept": return `inDept(?user, ${a.value})`;
          case "hasAttribute": return `hasAttribute(?ent, ${a.value})`;
          case "greaterThan": return `greaterThan(?attr, ${a.value})`;
          case "lessThan": return `lessThan(?attr, ${a.value})`;
        }
      });
    if (!bodyParts.length) return "（请添加 body 原子）";
    return `${bodyParts.join(" ∧ ")} → ${form.head_predicate}(?user, ?ent)`;
  })();

  return (
    <div className="space-y-5">
      {/* 基本信息 */}
      <div className="grid grid-cols-2 gap-4">
        <div className="space-y-1">
          <label className="text-xs opacity-60">规则名称</label>
          <input
            value={form.rule_name}
            onChange={(e) => setForm({ ...form, rule_name: e.target.value })}
            placeholder="如 FinanceCanView"
            className="w-full px-3 py-2 rounded text-sm"
            style={inputStyle}
          />
        </div>
        <div className="space-y-1">
          <label className="text-xs opacity-60">Head（结论）</label>
          <select
            value={form.head_predicate}
            onChange={(e) =>
              setForm({ ...form, head_predicate: e.target.value as "canView" | "canEdit" })
            }
            className="w-full px-3 py-2 rounded text-sm"
            style={inputStyle}
          >
            <option value="canView">canView</option>
            <option value="canEdit">canEdit</option>
          </select>
        </div>
      </div>

      <div className="space-y-1">
        <label className="text-xs opacity-60">描述（可选）</label>
        <input
          value={form.description}
          onChange={(e) => setForm({ ...form, description: e.target.value })}
          className="w-full px-3 py-2 rounded text-sm"
          style={inputStyle}
        />
      </div>

      {/* Body atoms */}
      <div className="space-y-2">
        <div className="flex items-center justify-between">
          <label className="text-xs opacity-60">Body 原子（前提条件）</label>
          <button
            onClick={addAtom}
            className="flex items-center gap-1 text-xs px-2 py-1 rounded"
            style={{ background: "var(--bg-elevated)", color: "var(--accent)" }}
          >
            <Plus size={11} /> 添加原子
          </button>
        </div>

        {form.body_json.length === 0 && (
          <p className="text-xs opacity-30 text-center py-4">
            点击「添加原子」构建规则前提
          </p>
        )}

        {form.body_json.map((atom, idx) => (
          <div
            key={idx}
            className="flex items-center gap-2 p-2 rounded"
            style={{ background: "var(--bg-elevated)", border: "1px solid var(--border)" }}
          >
            <GripVertical size={13} className="opacity-30 shrink-0" />
            <select
              value={atom.type}
              onChange={(e) => updateAtom(idx, { type: e.target.value as AtomType, value: "" })}
              className="px-2 py-1 rounded text-xs shrink-0"
              style={{ ...inputStyle, minWidth: "160px" }}
            >
              {(Object.keys(ATOM_LABELS) as AtomType[]).map((t) => (
                <option key={t} value={t}>
                  {ATOM_LABELS[t]}
                </option>
              ))}
            </select>
            {atom.type === "hasRole" ? (
              <select
                value={atom.value}
                onChange={(e) => updateAtom(idx, { value: e.target.value })}
                className="flex-1 px-2 py-1 rounded text-xs"
                style={inputStyle}
              >
                <option value="">选择角色…</option>
                {roles.map((r) => (
                  <option key={r.id} value={r.id}>{r.role_name} ({r.id})</option>
                ))}
              </select>
            ) : atom.type === "inDept" ? (
              <select
                value={atom.value}
                onChange={(e) => updateAtom(idx, { value: e.target.value })}
                className="flex-1 px-2 py-1 rounded text-xs"
                style={inputStyle}
              >
                <option value="">选择部门…</option>
                {depts.map((d) => (
                  <option key={d.id} value={d.id}>{d.dept_name} ({d.id})</option>
                ))}
              </select>
            ) : (
              <input
                value={atom.value}
                onChange={(e) => updateAtom(idx, { value: e.target.value })}
                placeholder={ATOM_PLACEHOLDER[atom.type]}
                className="flex-1 px-2 py-1 rounded text-xs"
                style={inputStyle}
              />
            )}
            <button
              onClick={() => removeAtom(idx)}
              className="opacity-40 hover:opacity-100 hover:text-red-400 transition-all shrink-0"
            >
              <Trash2 size={13} />
            </button>
          </div>
        ))}
      </div>

      {/* SWRL 预览 */}
      <div
        className="rounded p-3 font-mono text-xs"
        style={{ background: "var(--bg-elevated)", color: "var(--accent)", wordBreak: "break-all" }}
      >
        {swrlPreview}
      </div>

      {/* 启用开关 */}
      <label className="flex items-center gap-2 text-sm cursor-pointer">
        <input
          type="checkbox"
          checked={form.enabled}
          onChange={(e) => setForm({ ...form, enabled: e.target.checked })}
          className="accent-[var(--accent)]"
        />
        启用此规则
      </label>

      {/* 操作按钮 */}
      <div className="flex gap-2 justify-end pt-2 pr-16">
        <button
          onClick={onCancel}
          className="px-4 py-2 rounded text-sm"
          style={{ background: "var(--bg-elevated)" }}
        >
          取消
        </button>
        <button
          onClick={() => onSave(form)}
          disabled={saving || !form.rule_name}
          className="px-4 py-2 rounded text-sm font-medium"
          style={{ background: "var(--accent)", color: "#000" }}
        >
          {saving ? "保存中…" : "保存规则"}
        </button>
      </div>
    </div>
  );
}
