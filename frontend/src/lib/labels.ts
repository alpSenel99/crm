import type { Tone } from "@/components/ui/badge";

export const CAMPAIGN_STATUS: Record<string, { label: string; tone: Tone }> = {
  DRAFT: { label: "Taslak", tone: "neutral" },
  SCHEDULED: { label: "Zamanlandı", tone: "compass" },
  RUNNING: { label: "Gönderiliyor", tone: "compass" },
  PAUSED: { label: "Duraklatıldı", tone: "warn" },
  COMPLETED: { label: "Tamamlandı", tone: "consent" },
  CANCELLED: { label: "İptal edildi", tone: "outline" },
  FAILED: { label: "Başarısız", tone: "error" },
};

export const RECIPIENT_STATUS: Record<string, { label: string; tone: Tone }> = {
  PENDING: { label: "Bekliyor", tone: "neutral" },
  QUEUED: { label: "Sırada", tone: "neutral" },
  SENT: { label: "Gönderildi", tone: "compass" },
  DELIVERED: { label: "İletildi", tone: "compass" },
  READ: { label: "Okundu", tone: "consent" },
  FAILED: { label: "Başarısız", tone: "error" },
  SKIPPED_NO_CONSENT: { label: "Rıza yok, atlandı", tone: "warn" },
  SKIPPED_INVALID: { label: "Geçersiz numara", tone: "outline" },
};

export const TEMPLATE_STATUS: Record<string, { label: string; tone: Tone }> = {
  DRAFT: { label: "Taslak", tone: "neutral" },
  PENDING: { label: "Meta incelemesinde", tone: "warn" },
  APPROVED: { label: "Onaylı", tone: "consent" },
  REJECTED: { label: "Reddedildi", tone: "error" },
};

export const TEMPLATE_CATEGORY: Record<string, string> = {
  MARKETING: "Pazarlama",
  UTILITY: "Bilgilendirme",
  AUTHENTICATION: "Doğrulama",
};

export const CONV_STATUS: Record<string, { label: string; tone: Tone }> = {
  OPEN: { label: "Açık", tone: "warn" },
  ASSIGNED: { label: "Üstlenildi", tone: "compass" },
  RESOLVED: { label: "Çözüldü", tone: "outline" },
};

export const RUN_STATUS: Record<string, { label: string; tone: Tone }> = {
  RUNNING: { label: "Çalışıyor", tone: "compass" },
  WAITING_INPUT: { label: "Yanıt bekliyor", tone: "compass" },
  COMPLETED: { label: "Tamamlandı", tone: "consent" },
  HANDED_OFF: { label: "Temsilciye devredildi", tone: "warn" },
  EXPIRED: { label: "Süresi doldu", tone: "outline" },
  FAILED: { label: "Hata", tone: "error" },
};

export const TASK_STATUS: Record<string, { label: string; tone: Tone }> = {
  OPEN: { label: "Açık", tone: "warn" },
  IN_PROGRESS: { label: "Sürüyor", tone: "compass" },
  DONE: { label: "Bitti", tone: "consent" },
};

export const VOLUNTEER_STATUS: Record<string, { label: string; tone: Tone }> = {
  NEW: { label: "Yeni", tone: "warn" },
  ASSIGNED: { label: "Görüşülüyor", tone: "compass" },
  ACTIVE: { label: "Aktif gönüllü", tone: "consent" },
  REJECTED: { label: "Olumsuz", tone: "outline" },
};

export const MSG_STATUS: Record<string, string> = {
  PENDING: "Gönderiliyor",
  SENT: "Gönderildi",
  DELIVERED: "İletildi",
  READ: "Okundu",
  FAILED: "İletilemedi",
  RECEIVED: "Alındı",
};

export const ROLE_LABEL: Record<string, string> = {
  SUPER_ADMIN: "Genel merkez yöneticisi",
  PROVINCE_ADMIN: "İl yöneticisi",
  DISTRICT_ADMIN: "İlçe yöneticisi",
  VOLUNTEER: "Gönüllü",
};

export const MEMBERSHIP: Record<string, string> = {
  ACTIVE: "Aktif üye",
  PASSIVE: "Pasif üye",
  PROSPECT: "Aday",
};

export const COMPLAINT_STATUS: Record<string, { label: string; tone: Tone }> = {
  NEW: { label: "Yeni", tone: "compass" },
  FORWARDED: { label: "İletildi", tone: "compass" },
  REPLIED: { label: "Cevap geldi", tone: "warn" },
  RESOLVED: { label: "Çözüldü", tone: "consent" },
  CLOSED: { label: "Kapatıldı", tone: "outline" },
};

export const URGENCY_LABEL: Record<string, string> = { LOW: "Düşük", NORMAL: "Normal", HIGH: "Acil" };
