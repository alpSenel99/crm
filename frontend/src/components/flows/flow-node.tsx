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
  type ButtonDef,
  branchesOf,
  branchSummary,
  DEFAULT_HANDLE,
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
  const { trigger, labels, problems } = useContext(CanvasContext);
  const t = type as NodeType;
  const Icon = ICONS[t] ?? Zap;
  const fam = FAMILY[t];
  const text = preview({ id, type: t, data, position: { x: 0, y: 0 } }, trigger);
  const problem = problems[id];
  const branches = t === "CONDITION" ? branchesOf(data) : [];
  const buttons = t === "SEND_INTERACTIVE_BUTTONS" && Array.isArray(data.buttons) ? (data.buttons as ButtonDef[]) : [];

  return (
    <div
      className={cn(
        "w-[260px] rounded-[10px] border bg-surface text-left shadow-[0_1px_2px_rgba(20,38,43,0.06)]",
        selected ? "border-compass ring-2 ring-compass/25" : "border-rule",
        problem === "error" && !selected && "border-error",
      )}
      style={{ borderTopWidth: 3, borderTopColor: fam.accent }}
    >
      {t !== "TRIGGER" ? <Handle type="target" position={Position.Top} className={handleCls} /> : null}
      <div className="flex items-center gap-2 px-3 pt-2.5">
        <Icon className="size-3.5 shrink-0 text-ink-2" aria-hidden />
        <span className="truncate text-[11.5px] font-medium text-ink-3">{labels[t] ?? FALLBACK_LABELS[t]}</span>
        {WAITING.includes(t) ? (
          <span className="ml-auto shrink-0 rounded-[4px] bg-compass-wash px-1 text-[10.5px] font-medium text-compass-ink">
            yanıt bekler
          </span>
        ) : null}
        {problem ? (
          <span
            className={cn(
              "shrink-0 rounded-[4px] px-1 text-[10.5px] font-medium",
              WAITING.includes(t) ? "" : "ml-auto",
              problem === "error" ? "bg-error-wash text-error" : "bg-warn-wash text-warn",
            )}
          >
            {problem === "error" ? "hata" : "uyarı"}
          </span>
        ) : null}
      </div>
      <div className="px-3 pt-0.5 pb-2.5">
        <div className="truncate font-cond text-[15px] leading-snug font-semibold text-ink">
          {data.label || labels[t] || FALLBACK_LABELS[t]}
        </div>
        {text ? <p className="mt-0.5 line-clamp-2 text-[12.5px] leading-snug text-ink-2">{text}</p> : null}
        {buttons.length ? (
          <div className="mt-2 flex flex-wrap gap-1">
            {buttons.map((b) => (
              <span key={b.id} className="rounded-full border border-compass/40 px-2 text-[11.5px] text-compass-ink">
                {b.title}
              </span>
            ))}
          </div>
        ) : null}
      </div>

      {t === "CONDITION" ? (
        <div className="flex border-t border-rule-2">
          {[...branches.map((b) => ({ h: b.handle, text: branchSummary(b) })), { h: DEFAULT_HANDLE, text: "Diğer" }].map(
            (b) => (
              <div
                key={b.h}
                className="relative min-w-0 flex-1 border-r border-rule-2 px-1.5 pt-1 pb-2.5 text-center last:border-r-0"
                title={b.text}
              >
                <span className="block truncate text-[11px] text-ink-2">{b.text}</span>
                <Handle
                  type="source"
                  id={b.h}
                  position={Position.Bottom}
                  className={cn(handleCls, b.h === DEFAULT_HANDLE ? "!bg-ink-3" : "!bg-warn")}
                />
              </div>
            ),
          )}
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
