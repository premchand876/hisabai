import { useEffect, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, Plus, ShieldCheck, UserMinus } from "lucide-react";
import { api, type Business, type User } from "../lib/api";
import { useAuth } from "../lib/auth";

const input = "w-full rounded-xl border border-black/10 bg-card px-3.5 py-2.5 text-sm outline-none focus:border-secondary focus:ring-2 focus:ring-accent/50 disabled:opacity-60";
const label = "mb-1 block text-xs font-bold uppercase tracking-wider text-muted";
const btn = "inline-flex items-center gap-2 rounded-full bg-secondary px-4 py-2.5 text-sm font-bold text-white hover:bg-primary disabled:opacity-60";
const btnGhost = "inline-flex items-center gap-2 rounded-full bg-card px-4 py-2.5 text-sm font-bold text-primary ring-1 ring-black/10 hover:bg-ivory disabled:opacity-60";
const card = "rounded-3xl bg-card p-5 shadow-sm ring-1 ring-black/5";
const errMsg = (e: unknown) => e instanceof Error ? e.message : "Something went wrong.";

const LANGUAGES = [
  { id: "en", label: "English" },
  { id: "ur", label: "Urdu" },
  { id: "ur-roman", label: "Roman Urdu" },
];
const ALL_PERMISSIONS = [
  "invoice:read", "invoice:write", "payment:read", "payment:record",
  "customer:read", "customer:write", "expense:read", "expense:write",
  "document:upload", "document:read", "reminder:draft", "reminder:approve",
  "report:read", "report:export", "member:manage", "business:manage",
];

interface Member {
  membership_id: string; user_id: string; email: string; full_name: string;
  role: string; permissions: string[]; status: string;
}
interface AuditItem {
  id: string; action: string; entity_type: string; entity_id: string | null;
  actor_name: string | null; actor_email: string | null;
  summary: Record<string, unknown>; created_at: string | null;
}

function Notice({ msg, error }: { msg?: string; error?: string }) {
  if (error) return <p className="mb-3 rounded-2xl bg-red-50 px-4 py-3 text-sm font-semibold text-red-700">{error}</p>;
  if (msg) return <p className="mb-3 rounded-2xl bg-accent/30 px-4 py-3 text-sm font-semibold text-primary">{msg}</p>;
  return null;
}

export function SettingsPage() {
  const { user, activeBusinessId, activeMembership, updateUser,
          refreshMemberships } = useAuth();
  const bizId = activeBusinessId ?? "";
  const biz = activeMembership?.business;
  const myRole = activeMembership?.role ?? "staff";
  const isOwner = myRole === "owner";
  const canManageBusiness = myRole === "owner" || myRole === "admin";
  const qc = useQueryClient();

  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const ok = (m: string) => { setMsg(m); setError(""); };
  const fail = (e: unknown) => { setError(errMsg(e)); setMsg(""); };

  /* profile */
  const [fullName, setFullName] = useState(user?.full_name ?? "");
  const [language, setLanguage] = useState(user?.preferred_language ?? "en");
  useEffect(() => {
    setFullName(user?.full_name ?? "");
    setLanguage(user?.preferred_language ?? "en");
  }, [user?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const saveProfile = useMutation({
    mutationFn: () => api<{ user: User }>("/auth/me", {
      method: "PATCH",
      body: JSON.stringify({ full_name: fullName, preferred_language: language }),
    }),
    onSuccess: (r) => { updateUser(r.user); ok("Profile saved."); },
    onError: fail,
  });

  /* password */
  const [currentPw, setCurrentPw] = useState("");
  const [newPw, setNewPw] = useState("");
  const changePw = useMutation({
    mutationFn: () => api<{ message: string }>("/auth/change-password", {
      method: "POST",
      body: JSON.stringify({ current_password: currentPw, new_password: newPw }),
    }),
    onSuccess: (r) => { setCurrentPw(""); setNewPw(""); ok(r.message); },
    onError: fail,
  });

  /* business */
  const [bizForm, setBizForm] = useState<Record<string, string>>({});
  useEffect(() => {
    if (biz) setBizForm({
      name: biz.name, business_type: biz.business_type, email: biz.email ?? "",
      phone: biz.phone ?? "", address: biz.address ?? "",
      currency_code: biz.currency_code, timezone: biz.timezone,
      preferred_language: biz.preferred_language,
    });
  }, [biz?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  const saveBusiness = useMutation({
    mutationFn: () => api<Business>(`/businesses/${bizId}`, {
      method: "PATCH",
      body: JSON.stringify(Object.fromEntries(
        Object.entries(bizForm).map(([k, v]) => [k, v.trim() === "" ? null : v]))),
    }),
    onSuccess: async () => { await refreshMemberships(); ok("Business settings saved."); },
    onError: fail,
  });

  /* members */
  const members = useQuery({
    queryKey: ["members", bizId],
    queryFn: () => api<Member[]>(`/businesses/${bizId}/members`),
    enabled: !!bizId,
  });
  const [newEmail, setNewEmail] = useState("");
  const [newRole, setNewRole] = useState("staff");
  const addMember = useMutation({
    mutationFn: () => api(`/businesses/${bizId}/members`, {
      method: "POST", body: JSON.stringify({ email: newEmail, role: newRole }),
    }),
    onSuccess: () => {
      setNewEmail(""); qc.invalidateQueries({ queryKey: ["members", bizId] });
      ok("Member added. They can now switch into this workspace.");
    },
    onError: fail,
  });
  const [editing, setEditing] = useState<string | null>(null);
  const [editPerms, setEditPerms] = useState<string[]>([]);
  const [editRole, setEditRole] = useState("staff");
  const saveMember = useMutation({
    mutationFn: (memberId: string) => api(`/businesses/${bizId}/members/${memberId}`, {
      method: "PATCH",
      body: JSON.stringify(isOwner
        ? { role: editRole, permissions: editPerms }
        : { role: editRole }),
    }),
    onSuccess: () => {
      setEditing(null); qc.invalidateQueries({ queryKey: ["members", bizId] });
      ok("Member updated.");
    },
    onError: fail,
  });
  const setMemberStatus = useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) =>
      api(`/businesses/${bizId}/members/${id}`, {
        method: "PATCH", body: JSON.stringify({ status }),
      }),
    onSuccess: (_d, v) => {
      qc.invalidateQueries({ queryKey: ["members", bizId] });
      ok(v.status === "suspended"
        ? "Member suspended — workspace access ended."
        : "Member reactivated.");
    },
    onError: fail,
  });

  /* audit */
  const audit = useQuery({
    queryKey: ["audit-logs", bizId],
    queryFn: () => api<{ items: AuditItem[]; total: number }>(
      "/audit-logs?limit=30"),
    enabled: !!bizId && canManageBusiness,
  });

  const submit = (fn: () => void) => (e: FormEvent) => { e.preventDefault(); fn(); };

  return <div>
    <div className="mb-6">
      <h1 className="text-2xl font-extrabold text-primary">Settings</h1>
      <p className="mt-1 text-sm text-muted">
        Profile, password, business details, members and activity for{" "}
        {biz?.name ?? "this workspace"}.
      </p>
    </div>
    <Notice msg={msg} error={error} />

    <div className="grid gap-4 lg:grid-cols-2">
      <section className={card}>
        <h2 className="mb-4 text-lg font-extrabold text-primary">Your profile</h2>
        <form className="space-y-3" onSubmit={submit(() => saveProfile.mutate())}>
          <div><label className={label}>Full name</label>
            <input className={input} value={fullName} required minLength={2}
              onChange={(e) => setFullName(e.target.value)} /></div>
          <div><label className={label}>Email (login identity)</label>
            <input className={input} value={user?.email ?? ""} disabled /></div>
          <div><label className={label}>Preferred language</label>
            <select className={input} value={language}
              onChange={(e) => setLanguage(e.target.value)}>
              {LANGUAGES.map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}
            </select></div>
          <button className={btn} disabled={saveProfile.isPending}>
            {saveProfile.isPending && <Loader2 className="animate-spin" size={16} />}
            Save profile</button>
        </form>

        <h2 className="mb-4 mt-8 text-lg font-extrabold text-primary">Change password</h2>
        <form className="space-y-3" onSubmit={submit(() => changePw.mutate())}>
          <div><label className={label}>Current password</label>
            <input type="password" className={input} value={currentPw} required
              autoComplete="current-password"
              onChange={(e) => setCurrentPw(e.target.value)} /></div>
          <div><label className={label}>New password (at least 8 characters)</label>
            <input type="password" className={input} value={newPw} required minLength={8}
              autoComplete="new-password"
              onChange={(e) => setNewPw(e.target.value)} /></div>
          <p className="text-xs text-muted">
            Changing your password signs out your other sessions. This session stays signed in.
          </p>
          <button className={btn} disabled={changePw.isPending}>
            {changePw.isPending && <Loader2 className="animate-spin" size={16} />}
            Change password</button>
        </form>
      </section>

      <section className={card}>
        <h2 className="mb-4 text-lg font-extrabold text-primary">Business settings</h2>
        {!canManageBusiness && <p className="mb-3 text-sm font-medium text-muted">
          Only the owner or an admin can change business settings. You can view them here.
        </p>}
        <form className="grid gap-3 sm:grid-cols-2"
          onSubmit={submit(() => saveBusiness.mutate())}>
          {([
            ["name", "Business name"], ["business_type", "Business type"],
            ["email", "Business email"], ["phone", "Phone"],
            ["currency_code", "Currency (3 letters)"], ["timezone", "Timezone"],
          ] as const).map(([key, text]) =>
            <div key={key}><label className={label}>{text}</label>
              <input className={input} value={bizForm[key] ?? ""}
                disabled={!canManageBusiness}
                onChange={(e) => setBizForm({ ...bizForm, [key]: e.target.value })} />
            </div>)}
          <div><label className={label}>Preferred language</label>
            <select className={input} value={bizForm.preferred_language ?? "en"}
              disabled={!canManageBusiness}
              onChange={(e) => setBizForm({ ...bizForm, preferred_language: e.target.value })}>
              {LANGUAGES.map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}
            </select></div>
          <div className="sm:col-span-2"><label className={label}>Address</label>
            <input className={input} value={bizForm.address ?? ""}
              disabled={!canManageBusiness}
              onChange={(e) => setBizForm({ ...bizForm, address: e.target.value })} /></div>
          {canManageBusiness &&
            <button className={btn} disabled={saveBusiness.isPending}>
              {saveBusiness.isPending && <Loader2 className="animate-spin" size={16} />}
              Save business settings</button>}
        </form>
      </section>
    </div>

    <section className={`${card} mt-4`}>
      <h2 className="mb-1 text-lg font-extrabold text-primary">Members &amp; roles</h2>
      <p className="mb-4 text-sm text-muted">
        Permissions apply per workspace. Only the owner can change roles and
        permissions; a workspace always keeps at least one active owner.
      </p>
      {members.isLoading && <Loader2 className="animate-spin text-secondary" size={24} />}
      {members.isError && <p className="font-semibold text-red-700">{errMsg(members.error)}</p>}
      <div className="space-y-3">
        {(members.data ?? []).map((m) =>
          <div key={m.membership_id} className="rounded-2xl bg-ivory p-4 ring-1 ring-black/5">
            <div className="flex flex-wrap items-center gap-3">
              <span className="grid h-9 w-9 place-items-center rounded-full bg-secondary text-sm font-bold text-white">
                {m.full_name.charAt(0).toUpperCase()}</span>
              <div className="min-w-0 flex-1">
                <p className="truncate font-bold text-primary">{m.full_name}</p>
                <p className="truncate text-xs text-muted">{m.email}</p>
              </div>
              <span className="rounded-full bg-accent/40 px-2.5 py-1 text-[11px] font-bold capitalize text-primary">
                {m.role}</span>
              <span className={`rounded-full px-2.5 py-1 text-[11px] font-bold capitalize ${
                m.status === "active" ? "bg-accent/40 text-primary" : "bg-red-100 text-red-700"}`}>
                {m.status}</span>
              {canManageBusiness && <>
                <button className={btnGhost} onClick={() => {
                  setEditing(editing === m.membership_id ? null : m.membership_id);
                  setEditPerms(m.permissions); setEditRole(m.role);
                }}>Edit</button>
                {m.status === "active"
                  ? <button className={btnGhost} disabled={setMemberStatus.isPending}
                      onClick={() => setMemberStatus.mutate(
                        { id: m.membership_id, status: "suspended" })}>
                      <UserMinus size={15} /> Suspend</button>
                  : <button className={btnGhost} disabled={setMemberStatus.isPending}
                      onClick={() => setMemberStatus.mutate(
                        { id: m.membership_id, status: "active" })}>
                      Reactivate</button>}
              </>}
            </div>
            <p className="mt-2 text-xs leading-relaxed text-muted">
              {m.permissions.length ? m.permissions.join(", ") : "No permissions granted."}
            </p>
            {editing === m.membership_id && <div className="mt-3 space-y-3">
              <div className="max-w-xs"><label className={label}>Role</label>
                <select className={input} value={editRole} disabled={!isOwner}
                  onChange={(e) => setEditRole(e.target.value)}>
                  {["owner", "admin", "staff"].map((r) =>
                    <option key={r} value={r}>{r}</option>)}
                </select>
                {!isOwner && <p className="mt-1 text-xs text-muted">
                  Only the owner can change roles and permissions.</p>}
              </div>
              {isOwner && <div>
                <p className={label}>Permissions</p>
                <div className="grid gap-1.5 sm:grid-cols-2 lg:grid-cols-3">
                  {ALL_PERMISSIONS.map((p) =>
                    <label key={p} className="flex items-center gap-2 text-sm">
                      <input type="checkbox" checked={editPerms.includes(p)}
                        onChange={(e) => setEditPerms(e.target.checked
                          ? [...editPerms, p]
                          : editPerms.filter((x) => x !== p))} />
                      {p}
                    </label>)}
                </div>
              </div>}
              <button className={btn} disabled={saveMember.isPending}
                onClick={() => saveMember.mutate(m.membership_id)}>
                <ShieldCheck size={16} /> Save member</button>
            </div>}
          </div>)}
      </div>

      {canManageBusiness && <form className="mt-5 grid gap-3 sm:grid-cols-[1fr_180px_auto]"
        onSubmit={submit(() => addMember.mutate())}>
        <div><label className={label}>Add member by email (must already have a HisabAI account)</label>
          <input type="email" className={input} value={newEmail} required
            placeholder="name@example.com"
            onChange={(e) => setNewEmail(e.target.value)} /></div>
        <div><label className={label}>Role</label>
          <select className={input} value={newRole}
            onChange={(e) => setNewRole(e.target.value)}>
            <option value="staff">staff</option>
            <option value="admin">admin</option>
            {isOwner && <option value="owner">owner</option>}
          </select></div>
        <button className={`${btn} self-end`} disabled={addMember.isPending}>
          <Plus size={16} /> Add member</button>
      </form>}
    </section>

    {canManageBusiness && <section className={`${card} mt-4`}>
      <h2 className="mb-1 text-lg font-extrabold text-primary">Activity (audit log)</h2>
      <p className="mb-4 text-sm text-muted">
        Latest actions in this workspace, newest first. Visible to owner and admin only.
      </p>
      {audit.isLoading && <Loader2 className="animate-spin text-secondary" size={24} />}
      {audit.isError && <p className="font-semibold text-red-700">{errMsg(audit.error)}</p>}
      {audit.data && audit.data.items.length === 0 &&
        <p className="py-6 text-center font-semibold text-muted">No activity recorded yet.</p>}
      <ul className="divide-y divide-black/5">
        {(audit.data?.items ?? []).map((a) =>
          <li key={a.id} className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 py-2.5 text-sm">
            <span className="font-bold text-primary">{a.action}</span>
            <span className="text-muted">{a.entity_type}</span>
            <span>{a.actor_name ?? a.actor_email ?? "system"}</span>
            <span className="ml-auto text-xs text-muted">
              {a.created_at ? new Date(a.created_at).toLocaleString() : ""}</span>
          </li>)}
      </ul>
    </section>}
  </div>;
}
