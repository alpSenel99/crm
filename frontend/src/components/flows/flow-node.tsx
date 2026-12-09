"use client";

import { Handle, type NodeProps, Position } from "@xyflow/react";
import {
  CircleStop,
  GitFork,
  Headset,
  type LucideIcon,
  ListChecks,
  ListTree,
  MessageSquareText,
  Tags,
  UserPen,
  BellRing,
  Zap,
} from "lucide-react";
import { createContext, useContext } from "react";
import { cn } from "@/lib/utils";
import {
  DEFAULT_HANDLE,
  exitsOf,
  FALLBACK_LABELS,
  FAMILY,
  type FlowNode,
  type NodeType,
  preview,
  TERMINAL,
  type TriggerConfig,
  WAITING,
} from "./model";

export const ICONS: Record<NodeType, LucideIcon> = {
  TRIGGER: Zap,
  SEND_TEXT: MessageSquareText,
  SEND_INTERACTIVE_BUTTONS: ListChecks,
  SEND_LIST_MENU: ListTree,
  CONDITION: GitFork,
  UPDATE_MEMBER_FIELD: UserPen,
  ADD_TAG: Tags,
  NOTIFY_ADMIN: BellRing,
  HANDOFF_TO_AGENT: Headset,
  END: CircleStop,
};

/** Kartların ihtiyaç duyduğu, düğüm verisinde olmayan bilgiler. */
export const CanvasContext = createContext<{
  trigger: TriggerConfig | undefined;
  labels: Record<string, string>;
  problems: Record<string, "error" | "warning">;
}>({ trigger: undefined, labels: {}, problems: {} });

const handleCls = "!size-2.5 !border-2 !border-surface !bg-ink-3";

export function FlowNodeCard({ id, type, data, selected }: NodeProps<FlowNode>) {
  const { trigger, problems } = useContext(CanvasContext);
  const t = type as NodeType;
  const Icon = ICONS[t] ?? Zap;
  const fam = FAMILY[t];
  const text = preview({ id, type: t, data, position: { x: 0, y: 0 } }, trigger);
  const problem = problems[id];
  const exits = exitsOf({ id, type: t, data, position: { x: 0, y: 0 } });
  const kind = FALLBACK_LABELS[t];

  return (
    <div
      className={cn(
        "w-[260px] rounded-[12px] border bg-surface text-left shadow-[0_1px_2px_rgba(20,38,43,0.06)]",
        selected ? "border-compass ring-2 ring-compass/25" : "border-rule",
        problem === "error" && !selected && "border-error",
      )}
      style={{ borderTopWidth: 3, borderTopColor: fam.accent }}
    >
      {t !== "TRIGGER" ? <Handle type="target" position={Position.Top} className={handleCls} /> : null}
      <div className="flex items-center gap-2 px-3 pt-2.5">
        <Icon className="size-3.5 shrink-0 text-ink-2" aria-hidden />
        <span className="truncate text-[11.5px] font-medium text-ink-3">{kind}</span>
        {WAITING.includes(t) ? (
          <span className="ml-auto shrink-0 rounded-full bg-compass-wash px-1 text-[10.5px] font-medium text-compass-ink">
            yanıt bekler
          </span>
        ) : null}
        {problem ? (
          <span
            className={cn(
              "shrink-0 rounded-full px-1 text-[10.5px] font-medium",
              WAITING.includes(t) ? "" : "ml-auto",
              problem === "error" ? "bg-error-wash text-error" : "bg-warn-wash text-warn",
            )}
          >
            {problem === "error" ? "hata" : "uyarı"}
          </span>
        ) : null}
      </div>
      <div className="px-3 pt-0.5 pb-2.5">
        <div className="truncate font-cond text-[15px] leading-snug font-bold text-ink">
          {data.label || kind}
        </div>
        {text ? <p className="mt-0.5 line-clamp-2 text-[12.5px] leading-snug text-ink-2">{text}</p> : null}
      </div>

      {exits ? (
        <div className="flex border-t border-rule-2">
          {exits.map((x) => (
            <div
              key={x.handle}
              className="relative min-w-0 flex-1 border-r border-rule-2 px-1.5 pt-1 pb-2.5 text-center last:border-r-0"
              title={x.handle === DEFAULT_HANDLE && WAITING.includes(t) ? "Ayrı çıkış verilmeyen cevaplar buradan devam eder" : x.text}
            >
              <span className={cn("block truncate text-[11px]", x.handle === DEFAULT_HANDLE ? "text-ink-3" : "font-semibold text-ink")}>
                {x.text}
              </span>
              <Handle
                type="source"
                id={x.handle}
                position={Position.Bottom}
                className={cn(handleCls, x.handle === DEFAULT_HANDLE ? "!bg-ink-3" : "!bg-compass")}
              />
            </div>
          ))}
        </div>
      ) : TERMINAL.includes(t) ? null : (
        <Handle type="source" position={Position.Bottom} className={cn(handleCls, "!bg-compass")} />
      )}
    </div>
  );
}

export const nodeTypes = Object.fromEntries(
  (Object.keys(FALLBACK_LABELS) as NodeType[]).map((k) => [k, FlowNodeCard]),
) as Record<NodeType, typeof FlowNodeCard>;
