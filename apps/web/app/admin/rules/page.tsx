"use client";

import { useEffect, useState } from "react";
import { Plus, Pencil, Trash2, ToggleLeft, ToggleRight } from "lucide-react";
import { adminApi, type AdminRule, type AdminRole, type AdminDept } from "../../../lib/api";
import { SwrlEditor, type SwrlRuleForm, type BodyAtom } from "../../../components/SwrlEditor";

const EMPTY_FORM: SwrlRuleForm = {
  rule_name: "",
  head_predicate: "canView",
  body_json: [],
  enabled: true,
  description: "",
};

function ruleToForm(r: AdminRule): SwrlRuleForm {
  return {
    rule_name: r.rule_name,
    head_predicate: r.head_predicate as "canView" | "canEdit",
    body_json: (r.body_json as BodyAtom[]) ?? [],
    enabled: r.enabled,
    description: r.description ?? "",
  };
}

export default function RulesPage() {
  const [rules, setRules] = useState<AdminRule[]>([]);
  const [roles, setRoles] = useState<AdminRole[]>([]);
  const [depts, setDepts] = useState<AdminDept[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<{ id: string | null; form: SwrlRuleForm } | null>(null);
  const [saving, setSaving] = useState(false);

  async function load() {
    setLoading(true);
    try {
      const [r, ro, de] = await Promise.all([
        adminApi.listRules(),
        adminApi.listRoles(),
        adminApi.listDepts(),
      ]);
      setRules(r);
      setRoles(ro);
      setDepts(de);
    } catch (e) {
      setError(String(e));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => { load(); }, []);

  async function handleSave(form: SwrlRuleForm) {
    setSaving(true);
    try {
      if (editing!.id) {
        await adminApi.updateRule(editing!.id, form);
      } else {
        await adminApi.createRule(form);
      }
      setEditing(null);
      load();
    } catch (e) {
      alert(String(e));
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(id: string, name: string) {
    if (!confirm(`删除规则「${name}」？`)) return;
    await adminApi.deleteRule(id);
    load();
  }

  async function handleToggle(rule: AdminRule) {
    await adminApi.updateRule(rule.id, { ...ruleToForm(rule), enabled: !rule.enabled });
    load();
  }

  if (loading) return <div className="text-sm opacity-50">加载中…</div>;
  if (error) return <div className="text-sm text-red-400">{error}</div>;

  if (editing) {
    return (
      <div className="space-y-4">
        <div className="flex items-center gap-3">
          <button
            onClick={() => setEditing(null)}
            className="text-sm opacity-50 hover:opacity-100 transition-opacity"
          >
            ← 返回列表
          </button>
          <h1 className="text-lg font-semibold">
            {editing.id ? "编辑规则" : "新建规则"}
          </h1>
        </div>
        <div
          className="rounded-lg p-6"
          style={{ border: "1px solid var(--border)", background: "var(--bg-surface)" }}
        >
          <SwrlEditor
            initial={editing.form}
            onSave={handleSave}
            onCancel={() => setEditing(null)}
            saving={saving}
            roles={roles}
            depts={depts}
          />
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h1 className="text-lg font-semibold">SWRL 规则</h1>
        <button
          onClick={() => setEditing({ id: null, form: EMPTY_FORM })}
          className="flex items-center gap-1.5 px-4 py-2 rounded-md text-sm font-semibold shadow-lg transition-opacity hover:opacity-90"
          style={{ background: "#3b82f6", color: "#fff", boxShadow: "0 0 14px rgba(59,130,246,0.5)" }}
        >
          <Plus size={15} /> 新建规则
        </button>
      </div>

      {rules.length === 0 ? (
        <div
          className="rounded-lg p-10 text-center space-y-4"
          style={{ border: "1px dashed var(--border)" }}
        >
          <p className="text-sm opacity-40">暂无 SWRL 规则</p>
          <p className="text-xs opacity-30">
            规则定义「满足什么条件的用户可以查看/编辑哪些企业数据」
          </p>
          <button
            onClick={() => setEditing({ id: null, form: EMPTY_FORM })}
            className="inline-flex items-center gap-2 px-5 py-2.5 rounded-md text-sm font-semibold transition-opacity hover:opacity-90"
            style={{ background: "var(--accent)", color: "#000", boxShadow: "0 0 14px color-mix(in srgb, var(--accent) 50%, transparent)" }}
          >
            <Plus size={15} /> 新建第一条规则
          </button>
        </div>
      ) : (
        <div className="space-y-2">
          {rules.map((rule) => (
            <div
              key={rule.id}
              className="rounded-lg px-4 py-3 flex items-start gap-4"
              style={{
                border: "1px solid var(--border)",
                background: "var(--bg-surface)",
                opacity: rule.enabled ? 1 : 0.5,
              }}
            >
              {/* toggle */}
              <button
                onClick={() => handleToggle(rule)}
                className="mt-0.5 shrink-0 transition-colors"
                style={{ color: rule.enabled ? "var(--accent)" : "var(--text-muted)" }}
                title={rule.enabled ? "点击禁用" : "点击启用"}
              >
                {rule.enabled ? <ToggleRight size={20} /> : <ToggleLeft size={20} />}
              </button>

              {/* content */}
              <div className="flex-1 min-w-0">
                <div className="flex items-center gap-2 mb-1">
                  <span className="font-medium text-sm">{rule.rule_name}</span>
                  <span
                    className="px-2 py-0.5 rounded text-xs"
                    style={{
                      background: "var(--bg-elevated)",
                      color: rule.head_predicate === "canView" ? "var(--accent)" : "#f59e0b",
                    }}
                  >
                    {rule.head_predicate}
                  </span>
                  {rule.description && (
                    <span className="text-xs opacity-40">{rule.description}</span>
                  )}
                </div>
                {/* body atoms */}
                <div className="flex flex-wrap gap-1.5">
                  {(rule.body_json as BodyAtom[]).map((atom, i) => (
                    <span
                      key={i}
                      className="px-2 py-0.5 rounded font-mono text-xs"
                      style={{ background: "var(--bg-elevated)", color: "var(--text-secondary)" }}
                    >
                      {atom.type}({atom.value})
                    </span>
                  ))}
                  {rule.body_json.length === 0 && (
                    <span className="text-xs opacity-30">无 body 原子</span>
                  )}
                </div>
              </div>

              {/* actions */}
              <div className="flex items-center gap-2 shrink-0">
                <button
                  onClick={() => setEditing({ id: rule.id, form: ruleToForm(rule) })}
                  className="opacity-40 hover:opacity-100 transition-opacity"
                >
                  <Pencil size={14} />
                </button>
                <button
                  onClick={() => handleDelete(rule.id, rule.rule_name)}
                  className="opacity-40 hover:opacity-100 hover:text-red-400 transition-all"
                >
                  <Trash2 size={14} />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
