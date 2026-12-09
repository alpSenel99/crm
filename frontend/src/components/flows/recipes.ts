import { autoLayout, DEFAULT_HANDLE, type FlowEdge, type FlowNode, type NodeData, type NodeType } from "./model";

/**
 * Hazır akışlar: sık kullanılan senaryolar tek tıkla kurulur, kullanıcı yalnızca metinleri düzenler.
 * Metinler örnektir; yayınlamadan önce teşkilatın kendi diliyle değiştirilmesi beklenir.
 */
export type Recipe = {
  key: string;
  title: string;
  summary: string;
  name: string;
  keywords: string[];
  description: string;
  build: (keywords: string[]) => { nodes: FlowNode[]; edges: FlowEdge[] };
};

type N = [id: string, type: NodeType, data: NodeData];
type E = [source: string, target: string, handle?: string];

function graph(keywords: string[], nodes: N[], edges: E[]) {
  const trigger: FlowNode = { id: "t1", type: "TRIGGER", position: { x: 0, y: 0 }, data: { label: triggerLabel(keywords) } };
  const ns: FlowNode[] = [trigger, ...nodes.map(([id, type, data]) => ({ id, type, data, position: { x: 0, y: 0 } }))];
  const es: FlowEdge[] = edges.map(([source, target, handle], i) => ({
    id: `e${i + 1}`,
    source,
    target,
    sourceHandle: handle ?? null,
  }));
  return { nodes: autoLayout(ns, es), edges: es };
}

export function triggerLabel(keywords: string[]) {
  return keywords.length ? `“${keywords.slice(0, 3).join("”, “")}” yazılınca` : "Anahtar kelime geldiğinde";
}

export const RECIPES: Recipe[] = [
  {
    key: "toplanti",
    title: "Toplantı katılım teyidi",
    summary: "Üyeye toplantıya gelip gelmeyeceğini sorar, cevabına göre etiketler ve teşekkür eder.",
    name: "Toplantı katılım teyidi",
    keywords: ["toplantı", "katılım"],
    description: "Katılacaklar toplanti_katilacak, katılamayacaklar toplanti_katilamayacak etiketini alır.",
    build: (kw) =>
      graph(
        kw,
        [
          [
            "q1",
            "SEND_INTERACTIVE_BUTTONS",
            {
              label: "Katılım sorusu",
              body: "Merhaba {{uye_adi}}, ilçe toplantımıza katılabilecek misiniz?",
              buttons: [
                { id: "katilacak", title: "Katılacağım" },
                { id: "katilamiyor", title: "Katılamayacağım" },
              ],
            },
          ],
          ["a1", "ADD_TAG", { label: "Katılacak", tags: ["toplanti_katilacak"], remove_tags: ["toplanti_katilamayacak"] }],
          ["s1", "SEND_TEXT", { label: "Teşekkür", text: "Teşekkürler {{uye_adi}}, sizi aramızda görmekten mutluluk duyacağız." }],
          ["a2", "ADD_TAG", { label: "Katılamayacak", tags: ["toplanti_katilamayacak"], remove_tags: ["toplanti_katilacak"] }],
          ["s2", "SEND_TEXT", { label: "Bilgi için teşekkür", text: "Haber verdiğiniz için teşekkürler. Bir sonraki toplantıda görüşmek üzere." }],
        ],
        [
          ["t1", "q1"],
          ["q1", "a1", "katilacak"],
          ["a1", "s1"],
          ["q1", "a2", "katilamiyor"],
          ["a2", "s2"],
        ],
      ),
  },
  {
    key: "gonullu",
    title: "Gönüllü başvurusu",
    summary: "Hangi alanda destek olmak istediğini sorar, başvuruyu ilçe yöneticisine iletir.",
    name: "Gönüllü başvurusu",
    keywords: ["gönüllü"],
    description: "Seçilen alan üyenin ilgi alanlarına eklenir; başvuru Görevler ve başvurular sayfasına düşer.",
    build: (kw) =>
      graph(
        kw,
        [
          [
            "q1",
            "SEND_LIST_MENU",
            {
              label: "Destek alanı",
              body: "Teşekkürler {{uye_adi}}! Hangi alanda destek olmak istersiniz?",
              button: "Alan seçin",
              save_to: "ilgi_alani",
              sections: [
                {
                  title: "",
                  rows: [
                    { id: "saha", title: "Saha ve stant" },
                    { id: "sosyal_medya", title: "Sosyal medya" },
                    { id: "sandik", title: "Sandık görevi" },
                    { id: "etkinlik", title: "Etkinlik organizasyonu" },
                  ],
                },
              ],
            },
          ],
          ["a1", "ADD_TAG", { label: "Gönüllü adayı", tags: ["gonullu_aday"], add_interest_from: "context.ilgi_alani_title" }],
          [
            "n1",
            "NOTIFY_ADMIN",
            {
              label: "İlçeye bildir",
              target: "district_admin",
              title: "Yeni gönüllü başvurusu",
              body: "{{member.full_name}}, {{context.ilgi_alani}} alanında gönüllü olmak istiyor.",
              create_volunteer_application: true,
            },
          ],
          [
            "s1",
            "SEND_TEXT",
            {
              label: "Teşekkür",
              text: "Başvurunuzu ilçe teşkilatımıza ilettik. En kısa sürede sizinle iletişime geçecekler.",
            },
          ],
        ],
        [
          ["t1", "q1"],
          ["q1", "a1", DEFAULT_HANDLE],
          ["a1", "n1"],
          ["n1", "s1"],
        ],
      ),
  },
  {
    key: "bilgi",
    title: "Bilgi hattı",
    summary: "Ne istediğini sorar; etkinlik ve üyelik için bilgi verir, isterse temsilciye bağlar.",
    name: "Bilgi hattı",
    keywords: ["bilgi", "yardım"],
    description: "Üç seçenekli karşılama menüsü; son seçenek sohbeti ilçe yöneticisine devreder.",
    build: (kw) =>
      graph(
        kw,
        [
          [
            "q1",
            "SEND_INTERACTIVE_BUTTONS",
            {
              label: "Karşılama menüsü",
              body: "Merhaba {{uye_adi}}, size nasıl yardımcı olabiliriz?",
              buttons: [
                { id: "etkinlik", title: "Etkinlikler" },
                { id: "uyelik", title: "Üyelik" },
                { id: "temsilci", title: "Biriyle görüşmek" },
              ],
            },
          ],
          [
            "s1",
            "SEND_TEXT",
            {
              label: "Etkinlik bilgisi",
              text: "Yaklaşan etkinliklerimizi size bu hattan duyuracağız. Bölgenizdeki program için ilçe başkanlığımıza da danışabilirsiniz.",
            },
          ],
          [
            "s2",
            "SEND_TEXT",
            {
              label: "Üyelik bilgisi",
              text: "Üyelik işlemleri için ilçe başkanlığımız size yardımcı olur. Bir temsilcimizle görüşmek isterseniz tekrar \"bilgi\" yazabilirsiniz.",
            },
          ],
          [
            "h1",
            "HANDOFF_TO_AGENT",
            {
              label: "Temsilciye bağla",
              target: "district_admin",
              message: "Sizi bir ekip arkadaşımıza aktarıyoruz; en kısa sürede dönüş yapılacak.",
            },
          ],
        ],
        [
          ["t1", "q1"],
          ["q1", "s1", "etkinlik"],
          ["q1", "s2", "uyelik"],
          ["q1", "h1", "temsilci"],
        ],
      ),
  },
  {
    key: "bos",
    title: "Boş akış",
    summary: "Yalnızca bir karşılama mesajıyla başlar; gerisini siz kurarsınız.",
    name: "",
    keywords: [],
    description: "",
    build: (kw) => graph(kw, [["s1", "SEND_TEXT", { label: "Karşılama", text: "Merhaba {{uye_adi}}," }]], [["t1", "s1"]]),
  },
];
