import {
  BarChart3,
  ClipboardList,
  FileText,
  Filter,
  GitBranch,
  HeartPulse,
  Inbox,
  Landmark,
  type LucideIcon,
  Megaphone,
  MessageCircle,
  MessageSquareDashed,
  MessageSquareWarning,
  ScrollText,
  ShieldCheck,
  Sparkles,
  Upload,
  UserCog,
  Users,
} from "lucide-react";

export type NavItem = { href: string; label: string; icon: LucideIcon; perm: string };

/** Menü grupları: günlük iş, kitle, iletişim, yönetim. Yetkisi olmayan öğe hiç gösterilmez. */
export const NAV: { label: string; items: NavItem[] }[] = [
  {
    label: "Günlük iş",
    items: [
      { href: "/", label: "Genel bakış", icon: BarChart3, perm: "report:read" },
      { href: "/gelen-kutusu", label: "Gelen kutusu", icon: Inbox, perm: "inbox:read" },
      { href: "/sikayetler", label: "Şikâyetler", icon: MessageSquareWarning, perm: "complaint:read" },
      { href: "/gorevler", label: "Görevler ve başvurular", icon: ClipboardList, perm: "inbox:read" },
    ],
  },
  {
    label: "Kitle",
    items: [
      { href: "/uyeler", label: "Üyeler", icon: Users, perm: "member:read" },
      { href: "/segmentler", label: "Segmentler", icon: Filter, perm: "member:read" },
      { href: "/ice-aktarma", label: "İçe aktarma", icon: Upload, perm: "member:import" },
    ],
  },
  {
    label: "İletişim",
    items: [
      { href: "/sablonlar", label: "Şablonlar", icon: FileText, perm: "template:read" },
      { href: "/kampanyalar", label: "Kampanyalar", icon: Megaphone, perm: "campaign:read" },
      { href: "/merciler", label: "Merciler", icon: Landmark, perm: "authority:manage" },
      { href: "/akislar", label: "Karar ağaçları", icon: GitBranch, perm: "flow:read" },
      { href: "/simulator", label: "WhatsApp simülatörü", icon: MessageSquareDashed, perm: "inbox:assign" },
    ],
  },
  {
    label: "Yönetim",
    items: [
      { href: "/kvkk", label: "KVKK işlemleri", icon: ShieldCheck, perm: "member:export" },
      { href: "/kullanicilar", label: "Kullanıcılar", icon: UserCog, perm: "user:read" },
      { href: "/denetim", label: "Denetim kaydı", icon: ScrollText, perm: "audit:read" },
      { href: "/whatsapp-baglantisi", label: "WhatsApp bağlantısı", icon: MessageCircle, perm: "system:read" },
      { href: "/yapay-zeka-baglantisi", label: "Yapay zekâ bağlantısı", icon: Sparkles, perm: "system:read" },
      { href: "/sistem-sagligi", label: "Sistem sağlığı", icon: HeartPulse, perm: "system:read" },
    ],
  },
];

export function firstAllowed(can: (p: string) => boolean) {
  for (const g of NAV) for (const i of g.items) if (can(i.perm)) return i.href;
  return "/hesap";
}
