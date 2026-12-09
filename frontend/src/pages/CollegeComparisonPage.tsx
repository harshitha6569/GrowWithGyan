import React, { useState, useEffect } from 'react';
import { useLocation, Link } from 'react-router-dom';
import {
  Scale,
  ArrowLeft,
  Trash2,
  CreditCard,
  TrendingUp,
} from 'lucide-react';
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid
} from 'recharts';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { useTranslation } from '../i18n/useTranslation';

export const CollegeComparisonPage: React.FC = () => {
  const location = useLocation();
  const { user } = useAuth();
  const { t, translateBranch, translateDistrict } = useTranslation();

  const preselected = location.state?.preselected || [];
  const [itemsToCompare, setItemsToCompare] = useState<any[]>(preselected);
  const [comparedData, setComparedData] = useState<any[]>([]);
  const [loading, setLoading] = useState(false);
  const [allColleges, setAllColleges] = useState<any[]>([]);
  const [selectedToAdd, setSelectedToAdd] = useState<string>('');

  const initialCount = itemsToCompare.length;

  useEffect(() => {
    if (initialCount === 0 && user) {
      api.getSavedColleges().then((saved) => {
        if (saved && saved.length > 0) {
          setItemsToCompare(saved.slice(0, 3));
        }
      }).catch(console.error);
    }

    api.getColleges({ limit: 250 }).then(data => {
      setAllColleges(data.items || []);
    }).catch(console.error);
  }, [user, initialCount]);

  useEffect(() => {
    const runComparison = async () => {
      if (itemsToCompare.length === 0) {
        setComparedData([]);
        return;
      }
      setLoading(true);
      try {
        const payload = itemsToCompare.map(c => ({
          college_id: c.college_id || c.id,
          branch_id: c.branch_id,
          category: c.category || 'GM'
        }));
        const res = await api.compareColleges(payload);
        setComparedData(res);
      } catch (e) {
        console.error(e);
      } finally {
        setLoading(false);
      }
    };
    runComparison();
  }, [itemsToCompare]);

  const handleRemove = (index: number) => {
    const updated = [...itemsToCompare];
    updated.splice(index, 1);
    setItemsToCompare(updated);
  };

  const handleAddCollege = (collegeIdStr: string) => {
    if (!collegeIdStr) return;
    if (itemsToCompare.length >= 5) {
      alert(t.compare.maxCompareAlert);
      return;
    }
    const colId = parseInt(collegeIdStr, 10);
    const col = allColleges.find(c => c.id === colId);
    if (!col) return;

    setItemsToCompare([...itemsToCompare, { college_id: col.id, branch_id: null, category: 'GM' }]);
    setSelectedToAdd('');
  };

  const formatCurrency = (val?: number) => {
    if (val === undefined || val === null || val <= 0) return t.common.notAvailable;
    return '₹' + Math.round(val).toLocaleString('en-IN');
  };

  const chartData = comparedData.map(c => ({
    name: c.college_code,
    fullName: c.official_name,
    cutoff: c.historical_closing_rank || 0,
    fee: c.tuition_fee || 0
  }));

  return (
    <div className="min-h-screen bg-[#080d1a] text-slate-100 py-10 px-4 sm:px-6 lg:px-8 relative overflow-hidden">
      <div className="glow-orb-blue top-10 left-10 opacity-50"></div>
      <div className="glow-orb-teal top-1/2 right-10 opacity-40"></div>

      <div className="max-w-7xl mx-auto relative z-10">
        <div className="mb-8 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <Link
              to="/results"
              className="inline-flex items-center gap-1.5 text-xs font-semibold text-cyan-400 hover:text-cyan-300 mb-2 transition-colors"
            >
              <ArrowLeft className="w-4 h-4" />
              <span>{t.compare.backToResults}</span>
            </Link>
            <h1 className="text-3xl sm:text-4xl font-black text-white tracking-tight flex items-center gap-2.5">
              <Scale className="w-8 h-8 text-cyan-400 shrink-0" />
              <span>{t.compare.title}</span>
            </h1>
            <p className="text-xs sm:text-sm text-slate-400 mt-1 max-w-2xl leading-relaxed">
              {t.compare.subtitle}
            </p>
          </div>

          {itemsToCompare.length < 5 && (
            <div className="flex items-center gap-2 self-start sm:self-auto">
              <select
                value={selectedToAdd}
                onChange={(e) => handleAddCollege(e.target.value)}
                className="glass-input px-3.5 py-2.5 rounded-xl text-xs bg-slate-900 text-white font-medium"
              >
                <option value="" className="bg-slate-900 text-white">{t.compare.addPlaceholder}</option>
                {allColleges.map((col) => (
                  <option key={col.id} value={col.id} className="bg-slate-900 text-white">
                    {col.college_code} — {col.official_name.substring(0, 35)}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>

        {itemsToCompare.length === 0 ? (
          <div className="glass-card rounded-3xl bg-slate-900/60 border border-slate-800 p-12 text-center text-xs text-slate-400 max-w-xl mx-auto shadow-xl">
            <Scale className="w-12 h-12 text-slate-600 mx-auto mb-3" />
            <h3 className="text-base font-bold text-white">{t.compare.emptyTitle}</h3>
            <p className="mt-2 text-slate-400 leading-relaxed">
              {t.compare.emptyDesc}
            </p>
            <Link
              to="/predict"
              className="mt-6 inline-flex items-center gap-2 px-6 py-2.5 gradient-btn text-white font-bold rounded-xl text-xs shadow-md"
            >
              {t.compare.computeRecommendations}
            </Link>
          </div>
        ) : loading ? (
          <div className="py-24 text-center text-slate-400 text-sm flex flex-col items-center gap-3">
            <div className="w-8 h-8 border-2 border-cyan-400 border-t-transparent rounded-full animate-spin"></div>
            <span>{t.compare.loadingText}</span>
          </div>
        ) : (
          <div className="space-y-8">
            {/* Comparison Matrix Table */}
            <div className="glass-card rounded-2xl bg-slate-900/80 border border-slate-800 shadow-2xl overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead>
                  <tr className="bg-slate-950 text-white divide-x divide-slate-800/80 border-b border-slate-800">
                    <th className="p-4 w-48 font-bold text-slate-400 uppercase tracking-wider text-[11px]">{t.compare.colFeature}</th>
                    {comparedData.map((c, i) => (
                      <th key={i} className="p-4 min-w-[220px] align-top">
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <span className="text-[10px] font-mono font-bold text-cyan-300 bg-cyan-950 border border-cyan-500/40 px-2 py-0.5 rounded-md">
                              {c.college_code}
                            </span>
                            <h4 className="font-bold text-white text-sm mt-1.5 leading-snug line-clamp-2">
                              {c.official_name}
                            </h4>
                          </div>
                          <button
                            type="button"
                            onClick={() => handleRemove(i)}
                            className="p-1.5 text-slate-400 hover:text-red-400 rounded-lg hover:bg-slate-800/60 transition-colors"
                            title={t.compare.removeTooltip}
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        </div>
                      </th>
                    ))}
                  </tr>
                </thead>

                <tbody className="divide-y divide-slate-800/60 text-slate-300">
                  <tr className="divide-x divide-slate-800/60 bg-slate-950/40">
                    <td className="p-3.5 font-bold text-white">{t.compare.rowLocation}</td>
                    {comparedData.map((c, i) => (
                      <td key={i} className="p-3.5 text-slate-300">{translateDistrict(c.district)}, {t.common.karnataka}</td>
                    ))}
                  </tr>

                  <tr className="divide-x divide-slate-800/60">
                    <td className="p-3.5 font-bold text-white">{t.compare.rowBranch}</td>
                    {comparedData.map((c, i) => (
                      <td key={i} className="p-3.5 font-semibold text-cyan-300">{translateBranch(c.branch_name)}</td>
                    ))}
                  </tr>

                  <tr className="divide-x divide-slate-800/60 bg-slate-950/40">
                    <td className="p-3.5 font-bold text-white">{t.compare.rowCutoff}</td>
                    {comparedData.map((c, i) => (
                      <td key={i} className="p-3.5 font-mono font-bold text-amber-300 text-sm">
                        {c.historical_closing_rank
                          ? Math.round(c.historical_closing_rank).toLocaleString('en-IN')
                          : t.common.notAvailable}
                        <span className="text-[10px] font-normal text-slate-400 block font-sans">
                          {t.compare.rowCategory} {c.category}
                        </span>
                      </td>
                    ))}
                  </tr>

                  <tr className="divide-x divide-slate-800/60">
                    <td className="p-3.5 font-bold text-white">{t.compare.rowTuition}</td>
                    {comparedData.map((c, i) => (
                      <td key={i} className="p-3.5 font-mono font-bold text-emerald-400 text-sm">
                        {formatCurrency(c.tuition_fee)}
                      </td>
                    ))}
                  </tr>

                  <tr className="divide-x divide-slate-800/60 bg-slate-950/40">
                    <td className="p-3.5 font-bold text-white">{t.compare.rowMandatory}</td>
                    {comparedData.map((c, i) => (
                      <td key={i} className="p-3.5 font-mono text-slate-300">{formatCurrency(c.mandatory_fees)}</td>
                    ))}
                  </tr>

                  <tr className="divide-x divide-slate-800/60">
                    <td className="p-3.5 font-bold text-white">{t.compare.rowHostelMess}</td>
                    {comparedData.map((c, i) => (
                      <td key={i} className="p-3.5 font-mono text-slate-300">{formatCurrency(c.hostel_mess_fee)}</td>
                    ))}
                  </tr>

                  <tr className="divide-x divide-slate-800/60 bg-slate-950/40">
                    <td className="p-3.5 font-bold text-white">{t.compare.rowTotalAnnual}</td>
                    {comparedData.map((c, i) => (
                      <td key={i} className="p-3.5 font-mono font-bold text-cyan-300 text-sm">
                        {formatCurrency(c.total_estimated_annual ?? c.total_annual_cost)}
                      </td>
                    ))}
                  </tr>

                  <tr className="divide-x divide-slate-800/60">
                    <td className="p-3.5 font-bold text-white">{t.compare.rowPlacementRate}</td>
                    {comparedData.map((c, i) => (
                      <td key={i} className="p-3.5 font-mono font-semibold text-emerald-400">
                        {c.placement_rate != null ? `${Number(c.placement_rate).toFixed(1)}%` : t.common.notAvailable}
                      </td>
                    ))}
                  </tr>

                  <tr className="divide-x divide-slate-800/60 bg-slate-950/40">
                    <td className="p-3.5 font-bold text-white">{t.compare.rowMedianSalary}</td>
                    {comparedData.map((c, i) => (
                      <td key={i} className="p-3.5 font-mono font-semibold text-amber-300">
                        {c.median_salary != null ? `₹${Number(c.median_salary).toFixed(2)} LPA` : t.common.notAvailable}
                      </td>
                    ))}
                  </tr>

                  <tr className="divide-x divide-slate-800/60">
                    <td className="p-3.5 font-bold text-white">{t.compare.rowAffiliation}</td>
                    {comparedData.map((c, i) => (
                      <td key={i} className="p-3.5 text-slate-300">{c.affiliation || 'VTU'}</td>
                    ))}
                  </tr>
                </tbody>
              </table>
            </div>

            {/* Visual Recharts Bar Charts Grid */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-8">
              <div className="glass-card rounded-2xl bg-slate-900/80 border border-slate-800 p-6 shadow-xl">
                <div className="flex items-center gap-2 mb-4">
                  <TrendingUp className="w-4 h-4 text-amber-400" />
                  <h3 className="font-bold text-white text-sm">
                    {t.compare.chartCutoffTitle}
                  </h3>
                </div>
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={chartData} margin={{ top: 10, right: 10, left: 0, bottom: 20 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                      <XAxis dataKey="name" stroke="#64748b" tick={{ fill: '#94a3b8', fontSize: 11 }} />
                      <YAxis stroke="#64748b" tick={{ fill: '#94a3b8', fontSize: 11 }} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#0f172a',
                          border: '1px solid #334155',
                          borderRadius: '12px',
                          color: '#f8fafc',
                          fontSize: '12px'
                        }}
                      />
                      <Bar dataKey="cutoff" fill="#f59e0b" name={t.compare.chartCutoffSeries} radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>

              <div className="glass-card rounded-2xl bg-slate-900/80 border border-slate-800 p-6 shadow-xl">
                <div className="flex items-center gap-2 mb-4">
                  <CreditCard className="w-4 h-4 text-emerald-400" />
                  <h3 className="font-bold text-white text-sm">
                    {t.compare.chartFeeTitle}
                  </h3>
                </div>
                <div className="h-64">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={chartData} margin={{ top: 10, right: 10, left: 10, bottom: 20 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                      <XAxis dataKey="name" stroke="#64748b" tick={{ fill: '#94a3b8', fontSize: 11 }} />
                      <YAxis stroke="#64748b" tick={{ fill: '#94a3b8', fontSize: 11 }} tickFormatter={(val) => `₹${val / 1000}k`} />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: '#0f172a',
                          border: '1px solid #334155',
                          borderRadius: '12px',
                          color: '#f8fafc',
                          fontSize: '12px'
                        }}
                        formatter={(val: any) => [`₹${val.toLocaleString('en-IN')}`, t.compare.chartTooltipFee]}
                      />
                      <Bar dataKey="fee" fill="#10b981" name={t.compare.chartFeeSeries} radius={[6, 6, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};
