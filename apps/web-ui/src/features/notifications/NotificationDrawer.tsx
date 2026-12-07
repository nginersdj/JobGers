import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { dismissNotification, fetchNotifications, markAllNotificationsRead, type NotificationItem } from "../../shared/apiClient";
import { Badge, Drawer, type BadgeVariant } from "../../shared/components";
import { formatIstDateTime } from "../../shared/formatters";
import { navigate } from "../../shared/routes";
import { useOfflineStatus } from "../../shared/useOfflineStatus";

const COM_BADGE_VARIANTS: Record<NotificationItem["com_type"], BadgeVariant> = {
  "COM-001": "info", "COM-002": "success", "COM-003": "warning", "COM-004": "error", "COM-005": "default",
};

export function NotificationBell({ unreadCount, onClick }: { unreadCount?: number; onClick: () => void }) {
  const { isOffline } = useOfflineStatus();
  const { data } = useQuery({ queryKey: ["notifications"], queryFn: () => fetchNotifications(false), enabled: unreadCount === undefined && !isOffline, refetchInterval: 30_000, retry: false });
  const count = unreadCount ?? data?.unread_count ?? 0;
  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={count > 0 ? `Notifications (${count} unread)` : "Notifications"}
      className="relative inline-flex items-center gap-2 rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-800 hover:bg-slate-100"
    >
      <span>Alerts</span>
      {count > 0 ? <span aria-hidden="true" className="inline-flex min-w-5 items-center justify-center rounded-full bg-blue-700 px-1.5 py-0.5 text-xs font-bold text-white">{count}</span> : null}
    </button>
  );
}

export function NotificationDrawer({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  const queryClient = useQueryClient();
  const { isOffline } = useOfflineStatus();
  const notificationsQuery = useQuery({ queryKey: ["notifications"], queryFn: () => fetchNotifications(false), enabled: !isOffline, refetchInterval: 30_000, retry: false });
  const dismissMutation = useMutation({ mutationFn: dismissNotification, onSuccess: async () => { await queryClient.invalidateQueries({ queryKey: ["notifications"] }); } });
  const readAllMutation = useMutation({ mutationFn: markAllNotificationsRead, onSuccess: async () => { await queryClient.invalidateQueries({ queryKey: ["notifications"] }); } });

  const items = (notificationsQuery.data?.items ?? []).filter((item) => !item.is_dismissed).slice().sort((a, b) => b.created_at.localeCompare(a.created_at));
  const unreadCount = notificationsQuery.data?.unread_count ?? 0;

  return (
    <Drawer open={open} onOpenChange={onOpenChange} title="Notifications" description="In-product workspace alerts (no external emails or SMS sent).">
      <div className="mb-4 flex items-center justify-between">
        <span className="text-xs font-medium text-slate-600">{unreadCount} unread</span>
        <button type="button" onClick={() => readAllMutation.mutate()} disabled={readAllMutation.isPending || items.length === 0} className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-800 hover:bg-slate-100 disabled:opacity-50">
          Mark All Read
        </button>
      </div>
      {notificationsQuery.isLoading ? (
        <p role="status" className="text-sm text-slate-600">Loading notifications...</p>
      ) : items.length === 0 ? (
        <p className="rounded-lg border border-slate-200 bg-slate-50 p-4 text-center text-sm text-slate-700">No new notifications.</p>
      ) : (
        <ul className="space-y-3">
          {items.map((item) => (
            <li key={item.id} className={`rounded-lg border p-3 ${item.is_read ? "border-slate-200 bg-white" : "border-blue-300 bg-blue-50/50"}`}>
              <div className="flex items-center justify-between gap-2">
                <Badge variant={COM_BADGE_VARIANTS[item.com_type]}>{item.com_type}</Badge>
                <span className="text-xs text-slate-600">{formatIstDateTime(item.created_at)}</span>
              </div>
              <h3 className="mt-2 text-sm font-semibold text-slate-900">{item.title}</h3>
              <p className="mt-1 text-xs text-slate-700">{item.body}</p>
              <div className="mt-3 flex items-center justify-end gap-2">
                <button type="button" onClick={() => { navigate(item.target_route); onOpenChange(false); }} className="rounded bg-blue-700 px-2.5 py-1 text-xs font-semibold text-white hover:bg-blue-800">Open</button>
                <button type="button" onClick={() => dismissMutation.mutate(item.id)} disabled={dismissMutation.isPending} className="rounded border border-slate-300 bg-white px-2.5 py-1 text-xs font-medium text-slate-800 hover:bg-slate-100 disabled:opacity-50">Dismiss</button>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Drawer>
  );
}
