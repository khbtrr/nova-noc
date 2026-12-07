import React, { useMemo, useState } from 'react';
import { useAlerts } from '@/hooks/useAlerts';
import { useDevices } from '@/hooks/useDevices';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter } from '@/components/ui/dialog';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { Check, Plus, Trash2, ShieldAlert, Power } from 'lucide-react';
import { formatDate } from '@/lib/utils';

const METRIC_LABELS: Record<string, string> = {
  cpu_load: 'Beban CPU (%)',
  memory_usage: 'Penggunaan Memori (%)',
  rx_rate: 'Kecepatan RX (Mbps)',
  tx_rate: 'Kecepatan TX (Mbps)',
  device_offline: 'Perangkat Mati (Offline)',
};

const formatMetricLabel = (metricName?: string) => {
  if (!metricName) return '-';
  return METRIC_LABELS[metricName] || metricName;
};

const formatConditionLabel = (metricName: string, condition: string) => {
  if (metricName === 'device_offline') return 'Minimal (>=)';
  if (condition === 'gt') return 'Lebih Besar (>)';
  if (condition === 'lt') return 'Lebih Kecil (<)';
  if (condition === 'eq') return 'Sama Dengan (=)';
  return condition.toUpperCase();
};

const formatThresholdValue = (metricName: string, value: number) => {
  if (metricName === 'device_offline') return `${Math.round(value)}x gagal`;
  if (metricName === 'cpu_load' || metricName === 'memory_usage') return `${value}%`;
  return String(value);
};

export const AlertsPage: React.FC = () => {
  const { activeAlerts, alertHistory, rules, isLoadingAlerts, acknowledgeAlert, createRule, updateRule, deleteRule } = useAlerts();
  const { devices } = useDevices();
  const [tab, setTab] = useState<'active' | 'history' | 'rules'>('active');
  const [isRuleModalOpen, setIsRuleModalOpen] = useState(false);

  const [metricName, setMetricName] = useState('cpu_load');
  const [targetDeviceId, setTargetDeviceId] = useState<string>('');
  const [condition, setCondition] = useState('gt');
  const [warningThreshold, setWarningThreshold] = useState(75);
  const [criticalThreshold, setCriticalThreshold] = useState(90);

  const isOfflineMetric = metricName === 'device_offline';

  const deviceNameMap = useMemo(() => {
    const map = new Map<number, string>();
    for (const d of devices) {
      map.set(Number(d.id), d.name);
    }
    return map;
  }, [devices]);

  const handleMetricChange = (nextMetric: string) => {
    setMetricName(nextMetric);
    if (nextMetric === 'device_offline') {
      setCondition('gt');
      setWarningThreshold(2);
      setCriticalThreshold(3);
    } else if (nextMetric === 'cpu_load') {
      setWarningThreshold(75);
      setCriticalThreshold(90);
    } else if (nextMetric === 'memory_usage') {
      setWarningThreshold(80);
      setCriticalThreshold(92);
    }
  };

  const handleCreateRule = async (e: React.FormEvent) => {
    e.preventDefault();
    const warnVal = isOfflineMetric ? Math.max(1, Math.round(Number(warningThreshold))) : Number(warningThreshold);
    const critVal = isOfflineMetric ? Math.max(warnVal, Math.round(Number(criticalThreshold))) : Number(criticalThreshold);
    createRule({
      device_id: targetDeviceId ? Number(targetDeviceId) : null,
      metric_name: metricName,
      condition: isOfflineMetric ? 'gt' : condition,
      warning_threshold: warnVal,
      critical_threshold: critVal,
      is_enabled: true,
    });
    setIsRuleModalOpen(false);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-100 tracking-tight">Manajemen Peringatan</h1>
          <p className="text-sm text-slate-400">Respons insiden dan konfigurasi aturan ambang batas</p>
        </div>

        <div className="flex flex-wrap items-center gap-2 bg-slate-900 p-1 rounded-lg border border-slate-800">
          {(['active', 'history', 'rules'] as const).map((t) => (
            <button
              key={t}
              type="button"
              onClick={() => setTab(t)}
              className={`px-4 py-2 min-h-[44px] rounded-md text-xs font-semibold uppercase tracking-wider transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-500 ${
                tab === t ? 'bg-cyan-500 text-slate-950' : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              {t === 'active'
                ? `Aktif (${activeAlerts.length})`
                : t === 'history'
                  ? 'Riwayat'
                  : `Aturan (${rules.length})`}
            </button>
          ))}
        </div>
      </div>

      {tab === 'active' && (
        <Card className="bg-slate-900 border-slate-800/80">
          <CardHeader>
            <CardTitle className="text-base text-slate-100">Peringatan Aktif</CardTitle>
          </CardHeader>
          <CardContent>
            {isLoadingAlerts ? (
              <div className="py-12 text-center text-slate-400 text-sm">Memuat data peringatan...</div>
            ) : (
              <Table>
                <TableHeader className="border-slate-800">
                  <TableRow className="border-slate-800">
                    <TableHead className="text-slate-400">Tingkat</TableHead>
                    <TableHead className="text-slate-400">Perangkat</TableHead>
                    <TableHead className="text-slate-400">Pesan</TableHead>
                    <TableHead className="text-slate-400">Metrik</TableHead>
                    <TableHead className="text-slate-400">Waktu</TableHead>
                    <TableHead className="text-right text-slate-400">Aksi</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {activeAlerts.length === 0 ? (
                    <TableRow className="border-slate-800">
                      <TableCell colSpan={6} className="text-center py-8 text-slate-400">
                        Tidak ada peringatan aktif. Seluruh sistem berjalan normal.
                      </TableCell>
                    </TableRow>
                  ) : (
                    activeAlerts.map((a) => (
                      <TableRow key={a.id} className="border-slate-800/60">
                        <TableCell>
                          <Badge
                            variant={
                              a.severity?.toUpperCase() === 'CRITICAL'
                                ? 'destructive'
                                : a.severity?.toUpperCase() === 'WARNING'
                                  ? 'warning'
                                  : 'default'
                            }
                          >
                            {a.severity}
                          </Badge>
                        </TableCell>
                        <TableCell className="font-medium text-slate-200">{a.device_name || `Device #${a.device_id}`}</TableCell>
                        <TableCell className="text-slate-300">{a.message}</TableCell>
                        <TableCell className="font-mono text-xs text-slate-400">
                          {a.metric_name === 'device_offline'
                            ? `Perangkat Mati: ${Math.round(Number(a.metric_value ?? 0))}x gagal poll (batas: ${a.threshold_value != null ? `${Math.round(Number(a.threshold_value))}x` : 'N/A'})`
                            : `${a.metric_name}: ${a.metric_value} (batas: ${a.threshold_value ?? 'N/A'})`}
                        </TableCell>
                        <TableCell className="text-xs text-slate-400">{formatDate(a.created_at)}</TableCell>
                        <TableCell className="text-right">
                          {!a.is_acknowledged && !a.acknowledged ? (
                            <Button
                              size="sm"
                              onClick={() => acknowledgeAlert(a.id)}
                              className="min-h-[44px] bg-emerald-500/20 text-emerald-400 hover:bg-emerald-500/30 border border-emerald-500/30"
                            >
                              <Check className="h-3.5 w-3.5 mr-1" /> Konfirmasi
                            </Button>
                          ) : (
                            <span className="text-xs text-slate-400 font-mono">Dikonfirmasi</span>
                          )}
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>
      )}

      {tab === 'history' && (
        <Card className="bg-slate-900 border-slate-800/80">
          <CardHeader>
            <CardTitle className="text-base text-slate-100">Riwayat Peringatan</CardTitle>
          </CardHeader>
          <CardContent>
            {isLoadingAlerts ? (
              <div className="py-12 text-center text-slate-400 text-sm">Memuat riwayat peringatan...</div>
            ) : (
              <Table>
                <TableHeader className="border-slate-800">
                  <TableRow className="border-slate-800">
                    <TableHead className="text-slate-400">Tingkat</TableHead>
                    <TableHead className="text-slate-400">Perangkat</TableHead>
                    <TableHead className="text-slate-400">Pesan</TableHead>
                    <TableHead className="text-slate-400">Dipicu Pada</TableHead>
                    <TableHead className="text-slate-400">Status</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {alertHistory.length === 0 ? (
                    <TableRow className="border-slate-800">
                      <TableCell colSpan={5} className="text-center py-8 text-slate-400">
                        Tidak ada riwayat peringatan yang tercatat.
                      </TableCell>
                    </TableRow>
                  ) : (
                    alertHistory.map((a) => (
                      <TableRow key={a.id} className="border-slate-800/60">
                        <TableCell>
                          <Badge variant="secondary">{a.severity}</Badge>
                        </TableCell>
                        <TableCell className="font-medium text-slate-200">{a.device_name || `Device #${a.device_id}`}</TableCell>
                        <TableCell className="text-slate-400">{a.message}</TableCell>
                        <TableCell className="text-xs text-slate-400">{formatDate(a.created_at)}</TableCell>
                        <TableCell>
                          <Badge variant="success">SELESAI</Badge>
                        </TableCell>
                      </TableRow>
                    ))
                  )}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>
      )}

      {tab === 'rules' && (
        <Card className="bg-slate-900 border-slate-800/80">
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle className="text-base text-slate-100">Aturan Ambang Batas Peringatan</CardTitle>
            <Button
              size="sm"
              onClick={() => setIsRuleModalOpen(true)}
              className="min-h-[44px] bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold"
            >
              <Plus className="h-4 w-4 mr-1.5" /> Buat Aturan
            </Button>
          </CardHeader>
          <CardContent>
            {rules.length === 0 ? (
              <div className="py-12 text-center text-slate-400 text-sm">
                Belum ada aturan ambang batas peringatan. Klik "Buat Aturan" untuk menambahkan aturan baru.
              </div>
            ) : (
              <Table>
                <TableHeader className="border-slate-800">
                  <TableRow className="border-slate-800">
                    <TableHead className="text-slate-400">Metrik</TableHead>
                    <TableHead className="text-slate-400">Target</TableHead>
                    <TableHead className="text-slate-400">Kondisi</TableHead>
                    <TableHead className="text-slate-400">Ambang Peringatan</TableHead>
                    <TableHead className="text-slate-400">Ambang Kritis</TableHead>
                    <TableHead className="text-slate-400">Status</TableHead>
                    <TableHead className="text-right text-slate-400">Aksi</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {rules.map((r) => (
                    <TableRow key={r.id} className="border-slate-800/60">
                      <TableCell>
                        <div className="font-semibold text-cyan-400">{formatMetricLabel(r.metric_name)}</div>
                        <div className="font-mono text-xs text-slate-400">{r.metric_name}</div>
                      </TableCell>
                      <TableCell className="text-slate-300 text-sm">
                        {r.device_id ? (deviceNameMap.get(Number(r.device_id)) || `Device #${r.device_id}`) : 'Semua Perangkat'}
                      </TableCell>
                      <TableCell className="text-slate-300 text-xs">{formatConditionLabel(r.metric_name, r.condition)}</TableCell>
                      <TableCell className="font-mono text-amber-400">{formatThresholdValue(r.metric_name, r.warning_threshold)}</TableCell>
                      <TableCell className="font-mono text-rose-400">{formatThresholdValue(r.metric_name, r.critical_threshold)}</TableCell>
                      <TableCell>
                        <Badge variant={r.is_enabled ? 'success' : 'secondary'}>
                          {r.is_enabled ? 'AKTIF' : 'NONAKTIF'}
                        </Badge>
                      </TableCell>
                      <TableCell className="text-right">
                        <div className="inline-flex items-center justify-end gap-1">
                          <Button
                            variant="ghost"
                            size="icon"
                            onClick={() => updateRule({ id: r.id, rule: { is_enabled: !r.is_enabled } })}
                            aria-label={`${r.is_enabled ? 'Nonaktifkan' : 'Aktifkan'} aturan ${formatMetricLabel(r.metric_name)}`}
                            title={r.is_enabled ? 'Nonaktifkan aturan' : 'Aktifkan aturan'}
                            className={`min-h-[44px] min-w-[44px] ${
                              r.is_enabled
                                ? 'text-emerald-400 hover:bg-emerald-500/10'
                                : 'text-slate-400 hover:bg-slate-800'
                            }`}
                          >
                            <Power className="h-4 w-4" />
                          </Button>
                          <Button
                            variant="ghost"
                            size="icon"
                            onClick={() => deleteRule(r.id)}
                            aria-label={`Hapus aturan ${formatMetricLabel(r.metric_name)}`}
                            className="min-h-[44px] min-w-[44px] text-rose-400 hover:bg-rose-500/10"
                          >
                            <Trash2 className="h-4 w-4" />
                          </Button>
                        </div>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>
      )}

      <Dialog open={isRuleModalOpen} onOpenChange={setIsRuleModalOpen}>
        <DialogContent className="bg-slate-900 border-slate-800 text-slate-100">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <ShieldAlert className="h-5 w-5 text-cyan-400" /> Buat Aturan Peringatan
            </DialogTitle>
          </DialogHeader>
          <form onSubmit={handleCreateRule} className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="rule-device">Target Perangkat</Label>
              <select
                id="rule-device"
                value={targetDeviceId}
                onChange={(e) => setTargetDeviceId(e.target.value)}
                className="flex min-h-[44px] w-full rounded-md border border-slate-800 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-500"
              >
                <option value="">Semua Perangkat (Global)</option>
                {devices.map((d) => (
                  <option key={d.id} value={String(d.id)}>
                    {d.name} ({d.host})
                  </option>
                ))}
              </select>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="space-y-2">
                <Label htmlFor="rule-metric">Nama Metrik</Label>
                <select
                  id="rule-metric"
                  value={metricName}
                  onChange={(e) => handleMetricChange(e.target.value)}
                  className="flex min-h-[44px] w-full rounded-md border border-slate-800 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-500"
                >
                  <option value="device_offline">Perangkat Mati (Offline)</option>
                  <option value="cpu_load">Beban CPU (%)</option>
                  <option value="memory_usage">Penggunaan Memori (%)</option>
                  <option value="rx_rate">Kecepatan RX (Mbps)</option>
                  <option value="tx_rate">Kecepatan TX (Mbps)</option>
                </select>
              </div>
              <div className="space-y-2">
                <Label htmlFor="rule-condition">Kondisi</Label>
                <select
                  id="rule-condition"
                  value={isOfflineMetric ? 'gt' : condition}
                  onChange={(e) => setCondition(e.target.value)}
                  disabled={isOfflineMetric}
                  className="flex min-h-[44px] w-full rounded-md border border-slate-800 bg-slate-950 px-3 py-2 text-sm text-slate-100 disabled:opacity-60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-cyan-500"
                >
                  {isOfflineMetric ? (
                    <option value="gt">Minimal Gagal Poll (&gt;=)</option>
                  ) : (
                    <>
                      <option value="gt">Lebih Besar Dari (&gt;)</option>
                      <option value="lt">Lebih Kecil Dari (&lt;)</option>
                      <option value="eq">Sama Dengan (=)</option>
                    </>
                  )}
                </select>
              </div>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
              <div className="space-y-2">
                <Label htmlFor="rule-warning">
                  {isOfflineMetric ? 'Ambang Peringatan (x Gagal Poll)' : 'Ambang Batas Peringatan (Warning)'}
                </Label>
                <Input
                  id="rule-warning"
                  type="number"
                  min={isOfflineMetric ? 1 : undefined}
                  step={isOfflineMetric ? 1 : 'any'}
                  value={warningThreshold}
                  onChange={(e) => setWarningThreshold(Number(e.target.value))}
                  className="min-h-[44px] bg-slate-950 border-slate-800"
                  required
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="rule-critical">
                  {isOfflineMetric ? 'Ambang Kritis (x Gagal Poll)' : 'Ambang Batas Kritis (Critical)'}
                </Label>
                <Input
                  id="rule-critical"
                  type="number"
                  min={isOfflineMetric ? 1 : undefined}
                  step={isOfflineMetric ? 1 : 'any'}
                  value={criticalThreshold}
                  onChange={(e) => setCriticalThreshold(Number(e.target.value))}
                  className="min-h-[44px] bg-slate-950 border-slate-800"
                  required
                />
              </div>
            </div>
            {isOfflineMetric && (
              <p className="text-xs text-slate-400">
                Notifikasi Telegram dikirim sekali saat jumlah kegagalan polling berturut-turut mencapai ambang, lalu notifikasi pemulihan dikirim otomatis saat perangkat kembali online.
              </p>
            )}
            <DialogFooter>
              <Button type="button" variant="ghost" onClick={() => setIsRuleModalOpen(false)} className="min-h-[44px]">
                Batal
              </Button>
              <Button type="submit" className="min-h-[44px] bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold">
                Simpan Aturan
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
};
export default AlertsPage;
