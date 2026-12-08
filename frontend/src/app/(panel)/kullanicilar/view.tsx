"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Search, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { RegionSelect } from "@/components/members/region-select";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Checkbox, Field, Input, Select } from "@/components/ui/field";
import { Empty, ErrorNote, PageHeader, Pager, Spinner } from "@/components/ui/page";
import { Table, Td, Th, Tr } from "@/components/ui/table";
import { api, type Schemas, unwrap } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useDebounced, useDistricts, useProvinces } from "@/lib/hooks";
import { ROLE_LABEL } from "@/lib/labels";
import { fmtAgo } from "@/lib/utils";

type User = Schemas["UserOut"];
type Role = Schemas["UserRole"];
const SIZE = 25;
const RANK: Role[] = ["SUPER_ADMIN", "PROVINCE_ADMIN", "DISTRICT_ADMIN", "VOLUNTEER"];

/** Yönetici yalnızca kendinden alt kademedeki rolleri atayabilir (genel merkez hepsini). */
function assignableRoles(mine: Role | undefined): Role[] {
  if (mine === "SUPER_ADMIN") return RANK;
  const i = RANK.indexOf(mine ?? "VOLUNTEER");
  return RANK.slice(i + 1);
}

function Region({ p, d }: { p: number | null; d: number | null }) {
  const provinces = useProvinces();
  const districts = useDistricts(p);
  if (!p) return <span className="text-ink-3">Tüm Türkiye</span>;
  const pn = provinces.data?.find((x) => x.id === p)?.name;
  const dn = districts.data?.find((x) => x.id === d)?.name;
  return (
    <span className="whitespace-nowrap">
      {pn}
      {dn ? ` / ${dn}` : ""}
    </span>
  );
}

export function UsersPage() {
  const { can } = useAuth();
  const [q, setQ] = useState("");
  const [role, setRole] = useState<Role | "">("");
  const [page, setPage] = useState(1);
  const term = useDebounced(q.trim(), 300);
  const [editing, setEditing] = useState<User | "new" | null>(null);
  const list = useQuery({
    queryKey: ["users", term, role, page],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/users", {
          params: { query: { q: term || undefined, role: role || undefined, limit: SIZE, offset: (page - 1) * SIZE } },
        }),
      ),
    placeholderData: keepPreviousData,
  });
  const manage = can("user:manage");

  return (
    <>
      <PageHeader
        title="Kullanıcılar"
        description="Panele erişen yöneticiler ve gönüllüler. Herkes yalnızca kendi bölgesindeki kayıtları görür; yöneticiler iki adımlı doğrulama kullanmak zorundadır."
        actions={
          manage ? (
            <Button size="sm" variant="primary" onClick={() => setEditing("new")}>
              <Plus /> Yeni kullanıcı
            </Button>
          ) : null
        }
      />
      <div className="mb-3 flex flex-wrap gap-3">
        <label className="relative w-72">
          <Search className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-ink-3" aria-hidden />
          <Input
            className="pl-8"
            aria-label="Kullanıcı ara"
            placeholder="Ad veya e-posta"
            value={q}
            onChange={(e) => {
              setQ(e.target.value);
              setPage(1);
            }}
          />
        </label>
        <Select
          className="w-56"
          aria-label="Rol"
          value={role}
          onChange={(e) => {
            setRole(e.target.value as Role | "");
            setPage(1);
          }}
        >
          <option value="">Tüm roller</option>
          {RANK.map((r) => (
            <option key={r} value={r}>
              {ROLE_LABEL[r]}
            </option>
          ))}
        </Select>
      </div>
      {list.isPending ? (
        <Spinner />
      ) : list.error ? (
        <ErrorNote error={list.error} />
      ) : list.data.items.length === 0 ? (
        <Empty title="Kullanıcı bulunamadı" />
      ) : (
        <>
          <Table>
            <thead>
              <tr>
                <Th>Ad</Th>
                <Th>Rol</Th>
                <Th>Bölge</Th>
                <Th>Güvenlik</Th>
                <Th>Son giriş</Th>
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((u) => (
                <Tr key={u.id} className={manage ? "cursor-pointer hover:bg-paper/70" : ""} onClick={() => manage && setEditing(u)}>
                  <Td>
                    <div className="flex items-center gap-2 font-medium">
                      {u.full_name}
                      {!u.is_active ? <Badge tone="outline">Pasif</Badge> : null}
                    </div>
                    <div className="text-[12.5px] text-ink-3">{u.email}</div>
                  </Td>
                  <Td>{ROLE_LABEL[u.role]}</Td>
                  <Td className="text-[13px] text-ink-2">
                    <Region p={u.province_id} d={u.district_id} />
                  </Td>
                  <Td>
                    {u.totp_enabled ? (
                      <span className="inline-flex items-center gap-1 text-[13px] text-consent">
                        <ShieldCheck className="size-3.5" /> 2FA açık
                      </span>
                    ) : (
                      <span className="text-[13px] text-ink-3">2FA kapalı</span>
                    )}
                  </Td>
                  <Td className="whitespace-nowrap text-[13px] text-ink-2">{u.last_login_at ? fmtAgo(u.last_login_at) : "Hiç girmedi"}</Td>
                </Tr>
              ))}
            </tbody>
          </Table>
          <Pager page={page} size={SIZE} total={list.data.total} onPage={setPage} />
        </>
      )}
      {editing ? <UserDialog key={editing === "new" ? "new" : editing.id} user={editing === "new" ? null : editing} onClose={() => setEditing(null)} /> : null}
    </>
  );
}

function UserDialog({ user, onClose }: { user: User | null; onClose: () => void }) {
  const { me } = useAuth();
  const qc = useQueryClient();
  const roles = assignableRoles(me?.role);
  const [fullName, setFullName] = useState(user?.full_name ?? "");
  const [email, setEmail] = useState(user?.email ?? "");
  const [phone, setPhone] = useState(user?.phone ?? "");
  const [role, setRole] = useState<Role>(user?.role ?? roles[roles.length - 1] ?? "VOLUNTEER");
  const [provinceId, setProvinceId] = useState<number | null>(user?.province_id ?? me?.province_id ?? null);
  const [districtId, setDistrictId] = useState<number | null>(user?.district_id ?? me?.district_id ?? null);
  const [password, setPassword] = useState("");
  const [active, setActive] = useState(user?.is_active ?? true);
  const self = user?.id === me?.id;
  const needsProvince = role !== "SUPER_ADMIN";
  const needsDistrict = role === "DISTRICT_ADMIN" || role === "VOLUNTEER";

  const done = (msg: string) => {
    toast.success(msg);
    qc.invalidateQueries({ queryKey: ["users"] });
    onClose();
  };
  const region = {
    province_id: needsProvince ? provinceId : null,
    district_id: needsDistrict ? districtId : null,
  };
  const save = useMutation({
    mutationFn: async () => {
      if (!user)
        return unwrap(
          api.POST("/api/v1/users", { body: { email, full_name: fullName, password, role, phone: phone || null, ...region } }),
        );
      return unwrap(
        api.PATCH("/api/v1/users/{user_id}", {
          params: { path: { user_id: user.id } },
          body: {
            full_name: fullName,
            phone: phone || null,
            ...(self ? {} : { role, ...region, is_active: active }),
            ...(password ? { password } : {}),
          },
        }),
      );
    },
    onSuccess: () => done(user ? "Kullanıcı güncellendi" : "Kullanıcı oluşturuldu"),
  });

  const regionMissing = (needsProvince && !provinceId) || (needsDistrict && !districtId);
  const roleLocked = self || (user != null && !roles.includes(user.role));

  return (
    <Dialog open onOpenChange={(v) => !v && onClose()}>
      <DialogContent
        title={user ? user.full_name : "Yeni kullanıcı"}
        description={
          user
            ? self
              ? "Kendi rolünüzü ve bölgenizi değiştiremezsiniz."
              : "Pasifleştirilen kullanıcı panele giremez; geçmiş kayıtları korunur."
            : "Yönetici rolleri ilk girişte iki adımlı doğrulama kurmak zorundadır."
        }
      >
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          <div className="grid grid-cols-2 gap-3">
            <Field label="Ad soyad" htmlFor="u-name">
              <Input id="u-name" required minLength={2} value={fullName} onChange={(e) => setFullName(e.target.value)} />
            </Field>
            <Field label="Telefon" htmlFor="u-phone">
              <Input id="u-phone" value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="+90…" />
            </Field>
          </div>
          <Field label="E-posta" htmlFor="u-email">
            <Input id="u-email" type="email" required disabled={!!user} value={email} onChange={(e) => setEmail(e.target.value)} />
          </Field>
          <Field label="Rol" htmlFor="u-role">
            <Select id="u-role" value={role} disabled={roleLocked} onChange={(e) => setRole(e.target.value as Role)}>
              {(roleLocked ? [role] : roles).map((r) => (
                <option key={r} value={r}>
                  {ROLE_LABEL[r]}
                </option>
              ))}
            </Select>
          </Field>
          {needsProvince && !roleLocked ? (
            <RegionSelect
              idPrefix="u-region"
              provinceId={provinceId}
              districtId={needsDistrict ? districtId : null}
              allowEmpty={false}
              emptyLabel="Seçin"
              onChange={(p, d) => {
                setProvinceId(p);
                setDistrictId(d);
              }}
            />
          ) : null}
          <Field
            label={user ? "Yeni parola (değiştirmek için)" : "Geçici parola"}
            htmlFor="u-pass"
            hint="En az 10 karakter; harf ve rakam içermeli. Kullanıcıya güvenli bir kanaldan iletin."
          >
            <Input
              id="u-pass"
              type="password"
              autoComplete="new-password"
              required={!user}
              minLength={10}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </Field>
          {user && !self ? <Checkbox label="Hesap etkin" checked={active} onChange={(e) => setActive(e.target.checked)} /> : null}
          {save.error ? <ErrorNote error={save.error} /> : null}
          <DialogFooter className="mt-1">
            <Button variant="ghost" onClick={onClose}>
              Vazgeç
            </Button>
            <Button type="submit" variant="primary" disabled={save.isPending || (!roleLocked && regionMissing)}>
              {user ? "Kaydet" : "Kullanıcıyı oluştur"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
