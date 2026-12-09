import React, { useState, useEffect, useCallback } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  Search,
  Compass,
  MapPin,
  ExternalLink,
  Award,
  ChevronRight,
  X,
  ShieldCheck,
  Table,
  Globe
} from 'lucide-react';
import { api } from '../services/api';
import { useTranslation } from '../i18n/useTranslation';
import { CollegeListItem, CollegeDetailResponse } from '../types';

export const CollegeExplorerPage: React.FC = () => {
  const { t, translateDistrict, translateCollegeType, translateBranch } = useTranslation();

  const [colleges, setColleges] = useState<CollegeListItem[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [limit, setLimit] = useState(12);
  const [loading, setLoading] = useState(true);

  const [searchParams, setSearchParams] = useSearchParams();
  const initialSearch = searchParams.get('search') || '';

  // Filters
  const [search, setSearch] = useState(initialSearch);
  const [district, setDistrict] = useState('All');
  const [collegeType, setCollegeType] = useState('All');
  const [sortBy] = useState('college_code');
  const [order] = useState('asc');

  // Metadata
  const [districts, setDistricts] = useState<string[]>([]);

  // Selected College Modal
  const [selectedCollegeId, setSelectedCollegeId] = useState<number | null>(null);
  const [collegeDetails, setCollegeDetails] = useState<CollegeDetailResponse | null>(null);
  const [detailsLoading, setDetailsLoading] = useState(false);

  useEffect(() => {
    api.getDistricts().then(setDistricts).catch(console.error);
  }, []);

  useEffect(() => {
    const paramSearch = searchParams.get('search') || '';
    setSearch(paramSearch);
    setPage(1);
  }, [searchParams]);

  const fetchColleges = useCallback(async (searchOverride?: string) => {
    setLoading(true);
    try {
      const activeSearch = searchOverride !== undefined ? searchOverride : search;
      const data = await api.getColleges({
        search: activeSearch,
        district: district === 'All' ? '' : district,
        college_type: collegeType === 'All' ? '' : collegeType,
        sort_by: sortBy,
        order,
        page,
        limit
      });
      setColleges(data.items || []);
      setTotal(data.total || 0);
    } catch (e) {
      console.error(e);
    } finally {
      setLoading(false);
    }
  }, [search, district, collegeType, sortBy, order, page, limit]);

  useEffect(() => {
    fetchColleges();
  }, [fetchColleges]);

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setPage(1);
    if (search.trim()) {
      setSearchParams({ search: search.trim() });
    } else {
      setSearchParams({});
    }
    fetchColleges(search);
  };

  const handleViewDetails = async (id: number) => {
    setSelectedCollegeId(id);
    setDetailsLoading(true);
    try {
      const data = await api.getCollegeDetails(id);
      setCollegeDetails(data);
    } catch (e) {
      console.error(e);
    } finally {
      setDetailsLoading(false);
    }
  };

  const formatCurrency = (val: number) => '₹' + Math.round(val).toLocaleString('en-IN');

  const getGoogleMapsUrl = (officialName: string, address?: string | null, dist?: string) => {
    const query =
      address && address.trim()
        ? `${officialName}, ${address.trim()}`
        : `${officialName}, ${dist || ''}, Karnataka`;
    return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(query)}`;
  };

  const getSafeWebsiteUrl = (rawUrl?: string | null): string | null => {
    const trimmed = (rawUrl || '').trim();
    if (!trimmed) return null;
    if (/^https?:\/\//i.test(trimmed)) return trimmed;
    if (/^javascript:/i.test(trimmed) || /^data:/i.test(trimmed)) return null;
    return `https://${trimmed}`;
  };

  const totalPages = Math.ceil(total / limit);

  return (
    <div className="min-h-screen bg-[#080d1a] text-slate-100 py-10 px-4 sm:px-6 lg:px-8 relative overflow-hidden">
      <div className="glow-orb-blue top-10 left-10 opacity-50"></div>
      <div className="glow-orb-teal top-1/2 right-10 opacity-40"></div>

      <div className="max-w-7xl mx-auto relative z-10">
        {/* Header */}
        <div className="mb-8">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-slate-900 border border-cyan-500/30 text-cyan-300 text-xs font-bold tracking-wide mb-2">
            <Compass className="w-3.5 h-3.5 text-cyan-400" />
            <span>{t.explorer.badge}</span>
          </div>
          <h1 className="text-3xl sm:text-4xl font-black text-white tracking-tight">
            {t.explorer.title}
          </h1>
          <p className="text-xs sm:text-sm text-slate-400 mt-2 max-w-2xl leading-relaxed">
            {t.explorer.subtitle}
          </p>
        </div>

        {/* Filters Bar */}
        <div className="glass-card rounded-2xl bg-slate-900/80 border border-slate-800 p-4 sm:p-5 shadow-xl mb-8">
          <form onSubmit={handleSearchSubmit} className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3.5 text-xs">
            {/* Search Box */}
            <div className="lg:col-span-2 relative">
              <Search className="w-4 h-4 text-slate-400 absolute left-3.5 top-3.5" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder={t.explorer.searchPlaceholder}
                className="glass-input w-full pl-10 pr-4 py-3 rounded-xl font-medium text-white placeholder-slate-500 text-xs"
              />
            </div>

            {/* District Filter */}
            <div>
              <select
                value={district}
                onChange={(e) => {
                  setDistrict(e.target.value);
                  setPage(1);
                }}
                className="glass-input w-full px-3.5 py-3 rounded-xl font-medium text-white bg-slate-900 text-xs"
              >
                <option value="All" className="bg-slate-900 text-white">{t.explorer.allDistricts}</option>
                {districts.map((d) => (
                  <option key={d} value={d} className="bg-slate-900 text-white">
                    {translateDistrict(d)}
                  </option>
                ))}
              </select>
            </div>

            {/* College Type */}
            <div>
              <select
                value={collegeType}
                onChange={(e) => {
                  setCollegeType(e.target.value);
                  setPage(1);
                }}
                className="glass-input w-full px-3.5 py-3 rounded-xl font-medium text-white bg-slate-900 text-xs"
              >
                <option value="All" className="bg-slate-900 text-white">{t.explorer.allTypes}</option>
                <option value="Government" className="bg-slate-900 text-white">{t.explorer.govtColleges}</option>
                <option value="Private / Autonomous" className="bg-slate-900 text-white">{t.explorer.autonomousInstitutions}</option>
                <option value="Private / VTU" className="bg-slate-900 text-white">{t.explorer.privateVtu}</option>
              </select>
            </div>

            {/* Search Button */}
            <div>
              <button
                type="submit"
                className="w-full h-full py-3 px-4 gradient-btn text-white font-bold rounded-xl text-xs flex items-center justify-center gap-2 shadow-lg shadow-cyan-500/20"
              >
                <Search className="w-4 h-4" />
                <span>{t.explorer.searchBtn}</span>
              </button>
            </div>
          </form>

          {/* Quick Filter Tag Buttons */}
          <div className="mt-4 pt-3 border-t border-slate-800/80 flex flex-wrap items-center gap-2 text-xs">
            <span className="text-slate-400 text-[11px] font-semibold">{t.explorer.quickPresets}</span>
            <button
              type="button"
              onClick={() => { setDistrict('Bengaluru Urban'); setPage(1); }}
              className={`px-2.5 py-1 rounded-lg border text-[11px] transition-colors ${
                district === 'Bengaluru Urban'
                  ? 'bg-cyan-950 text-cyan-300 border-cyan-500/50'
                  : 'bg-slate-800/60 text-slate-400 border-slate-700/60 hover:text-white'
              }`}
            >
              {t.explorer.presetBangalore}
            </button>
            <button
              type="button"
              onClick={() => { setDistrict('Mysuru'); setPage(1); }}
              className={`px-2.5 py-1 rounded-lg border text-[11px] transition-colors ${
                district === 'Mysuru'
                  ? 'bg-cyan-950 text-cyan-300 border-cyan-500/50'
                  : 'bg-slate-800/60 text-slate-400 border-slate-700/60 hover:text-white'
              }`}
            >
              {t.explorer.presetMysore}
            </button>
            <button
              type="button"
              onClick={() => { setCollegeType('Government'); setPage(1); }}
              className={`px-2.5 py-1 rounded-lg border text-[11px] transition-colors ${
                collegeType === 'Government'
                  ? 'bg-emerald-950 text-emerald-300 border-emerald-500/50'
                  : 'bg-slate-800/60 text-slate-400 border-slate-700/60 hover:text-white'
              }`}
            >
              {t.explorer.presetLowFee}
            </button>
            <button
              type="button"
              onClick={() => { setDistrict('All'); setCollegeType('All'); setSearch(''); setPage(1); }}
              className="px-2.5 py-1 rounded-lg text-slate-400 hover:text-white text-[11px] underline"
            >
              {t.explorer.resetFilters}
            </button>
          </div>
        </div>

        {/* Results Counter */}
        <div className="flex items-center justify-between mb-6 text-xs text-slate-400 flex-wrap gap-3">
          <div>
            {t.explorer.showing} <strong className="text-white font-mono">{colleges.length}</strong> {t.explorer.of}{' '}
            <strong className="text-white font-mono">{total}</strong> {t.explorer.engineeringColleges}
          </div>
          <div className="flex items-center gap-3 flex-wrap">
            <div className="inline-flex items-center gap-1 bg-slate-900/80 border border-slate-800 rounded-xl p-1 text-[11px]">
              {[12, 24, 60, 250].map((val) => (
                <button
                  key={val}
                  type="button"
                  onClick={() => {
                    setLimit(val);
                    setPage(1);
                  }}
                  className={`px-2.5 py-1 rounded-lg font-bold transition-colors ${
                    limit === val
                      ? 'bg-cyan-600 text-white'
                      : 'text-slate-400 hover:text-white'
                  }`}
                >
                  {val === 250 ? t.common.all : val}
                </button>
              ))}
            </div>
            <div className="text-[11px]">
              {t.explorer.codeSeries} <span className="font-mono text-cyan-400 font-bold">E001 - E328</span>
            </div>
          </div>
        </div>

        {/* Colleges Grid */}
        {loading ? (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
            {[...Array(6)].map((_, i) => (
              <div key={i} className="glass-card rounded-2xl bg-slate-900/60 border border-slate-800 p-6 h-60 animate-pulse"></div>
            ))}
          </div>
        ) : colleges.length === 0 ? (
          <div className="glass-card rounded-2xl bg-slate-900/60 border border-slate-800 p-12 text-center text-xs text-slate-400">
            {t.explorer.emptyResults}
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
            {colleges.map((col) => {
              const websiteUrl = getSafeWebsiteUrl(col.official_website);
              return (
              <div
                key={col.id}
                className="glass-card rounded-2xl bg-slate-900/75 border border-slate-800 hover:border-cyan-500/40 p-5 hover:shadow-[0_12px_36px_rgba(6,182,212,0.15)] transition-all flex flex-col justify-between group"
              >
                <div>
                  <div className="flex items-center justify-between mb-2 gap-2 flex-wrap">
                    <span className="text-xs font-mono font-bold text-cyan-300 bg-cyan-950/60 border border-cyan-500/40 px-2.5 py-0.5 rounded-md">
                      {col.college_code}
                    </span>
                    <div className="flex items-center gap-1.5 flex-wrap">
                      {col.nirf_rank && (
                        <span className="text-[10px] font-bold bg-amber-950/60 text-amber-300 border border-amber-500/30 px-2 py-0.5 rounded-full">
                          NIRF #{col.nirf_rank}
                        </span>
                      )}
                      {col.median_salary != null && (
                        <span className="text-[10px] font-bold bg-emerald-950/60 text-emerald-300 border border-emerald-500/30 px-2 py-0.5 rounded-full">
                          ₹{col.median_salary.toFixed(2)} {t.explorer.lpaSuffix}
                        </span>
                      )}
                      <span className="text-[11px] font-semibold text-slate-400 bg-slate-800/80 px-2.5 py-0.5 rounded-full border border-slate-700">
                        {translateCollegeType(col.college_type)}
                      </span>
                    </div>
                  </div>

                  <h3 className="text-base font-bold text-white group-hover:text-cyan-300 transition-colors leading-snug mt-2">
                    {col.official_name}
                  </h3>

                  <a
                    href={getGoogleMapsUrl(col.official_name, col.address, col.district)}
                    target="_blank"
                    rel="noopener noreferrer"
                    onClick={(e) => e.stopPropagation()}
                    title={t.explorer.openInMaps}
                    aria-label={`${t.explorer.openInMaps}: ${col.official_name}`}
                    className="inline-flex items-start gap-1.5 text-xs text-slate-400 hover:text-cyan-400 mt-2 transition-colors group/loc"
                  >
                    <MapPin className="w-3.5 h-3.5 text-cyan-400 shrink-0 mt-0.5" />
                    <span className="leading-relaxed underline decoration-cyan-500/30 underline-offset-2 group-hover/loc:decoration-cyan-400">
                      {col.address || `${translateDistrict(col.district)}, ${t.common.karnataka}`}
                    </span>
                    <ExternalLink className="w-3 h-3 shrink-0 mt-1 opacity-60 group-hover/loc:opacity-100" />
                  </a>

                  {websiteUrl && (
                    <div className="mt-2.5 flex justify-end">
                      <a
                        href={websiteUrl}
                        target="_blank"
                        rel="noopener noreferrer"
                        onClick={(e) => e.stopPropagation()}
                        title={`${t.explorer.visitWebsite}: ${websiteUrl}`}
                        aria-label={`${t.explorer.visitWebsite}: ${col.official_name}`}
                        className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-bold text-emerald-400 bg-emerald-500/10 hover:bg-emerald-500/20 border border-emerald-500/35 hover:border-emerald-400 transition-colors"
                      >
                        <Globe className="w-3.5 h-3.5 shrink-0" />
                        <span>{t.explorer.officialWebsite}</span>
                        <ExternalLink className="w-3 h-3 shrink-0 opacity-80" />
                      </a>
                    </div>
                  )}
                </div>

                <div className="mt-5 pt-4 border-t border-slate-800/80">
                  <div className="grid grid-cols-2 gap-2 text-xs mb-4">
                    <div className="bg-slate-950/60 p-2.5 rounded-xl border border-slate-800">
                      <span className="text-[10px] text-slate-400 block">{t.explorer.govtTuition}</span>
                      <span className="text-sm font-bold text-emerald-400 font-mono mt-0.5 block">
                        {col.min_govt_fee ? formatCurrency(col.min_govt_fee) : '₹96,574'}
                      </span>
                    </div>
                    <div className="bg-slate-950/60 p-2.5 rounded-xl border border-slate-800">
                      <span className="text-[10px] text-slate-400 block">{t.explorer.branches}</span>
                      <span className="text-sm font-bold text-cyan-300 font-mono mt-0.5 block">
                        {col.branches_count} {t.explorer.offeredSuffix}
                      </span>
                    </div>
                  </div>

                  <div className="flex items-center justify-between">
                    <span className="text-[11px] text-slate-500">
                      {t.explorer.affiliationLabel} <strong className="text-slate-300">{col.affiliation || 'VTU'}</strong>
                    </span>
                    <button
                      type="button"
                      onClick={() => handleViewDetails(col.id)}
                      className="inline-flex items-center gap-1 text-xs font-bold text-cyan-400 hover:text-cyan-300 group-hover:translate-x-0.5 transition-all"
                    >
                      <span>{t.explorer.viewDetails}</span>
                      <ChevronRight className="w-4 h-4" />
                    </button>
                  </div>
                </div>
              </div>
              );
            })}
          </div>
        )}

        {/* Pagination Controls */}
        {totalPages > 1 && (
          <div className="mt-10 flex items-center justify-center gap-3 text-xs">
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="px-4 py-2 rounded-xl bg-slate-900 border border-slate-700 text-slate-300 hover:text-white disabled:opacity-40 transition-colors"
            >
              {t.common.previous}
            </button>
            <span className="text-slate-400 font-medium">
              {t.explorer.pageWord} <strong className="text-white font-mono">{page}</strong> {t.explorer.of}{' '}
              <strong className="text-white font-mono">{totalPages}</strong>
            </span>
            <button
              type="button"
              disabled={page >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
              className="px-4 py-2 rounded-xl bg-slate-900 border border-slate-700 text-slate-300 hover:text-white disabled:opacity-40 transition-colors"
            >
              {t.common.next}
            </button>
          </div>
        )}
      </div>

      {/* College Detail Modal Dialog */}
      {selectedCollegeId && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/80 backdrop-blur-md animate-in fade-in duration-200">
          <div className="glass-card bg-slate-900/95 border border-slate-700/80 rounded-3xl max-w-3xl w-full max-h-[85vh] overflow-y-auto p-6 sm:p-8 shadow-2xl relative text-xs">
            <button
              type="button"
              onClick={() => {
                setSelectedCollegeId(null);
                setCollegeDetails(null);
              }}
              aria-label={t.common.close}
              className="absolute top-5 right-5 p-2 rounded-xl bg-slate-800 text-slate-400 hover:text-white transition-colors"
            >
              <X className="w-5 h-5" />
            </button>

            {detailsLoading || !collegeDetails ? (
              <div className="py-20 text-center text-slate-400 flex flex-col items-center gap-3">
                <div className="w-8 h-8 border-2 border-cyan-400 border-t-transparent rounded-full animate-spin"></div>
                <span>{t.explorer.loadingModal}</span>
              </div>
            ) : (
              <div className="space-y-6">
                <div>
                  <div className="flex items-center gap-2 mb-2 flex-wrap">
                    <span className="text-xs font-mono font-bold text-cyan-300 bg-cyan-950 border border-cyan-500/40 px-2.5 py-0.5 rounded-md">
                      {collegeDetails.college_code}
                    </span>
                    <span className="text-xs text-slate-400 bg-slate-800 px-2.5 py-0.5 rounded-full">
                      {translateCollegeType(collegeDetails.college_type)}
                    </span>
                    {collegeDetails.nirf_rank && (
                      <span className="text-xs font-bold bg-amber-950 text-amber-300 border border-amber-500/30 px-2.5 py-0.5 rounded-full flex items-center gap-1">
                        <Award className="w-3 h-3 text-amber-400" />
                        NIRF #{collegeDetails.nirf_rank}
                      </span>
                    )}
                  </div>

                  <h2 className="text-xl sm:text-2xl font-black text-white">
                    {collegeDetails.official_name}
                  </h2>

                  <div className="flex flex-wrap items-start gap-x-2 gap-y-1 text-xs text-slate-400 mt-2">
                    <a
                      href={getGoogleMapsUrl(
                        collegeDetails.official_name,
                        collegeDetails.address,
                        collegeDetails.district
                      )}
                      target="_blank"
                      rel="noopener noreferrer"
                      title={t.explorer.openInMaps}
                      aria-label={`${t.explorer.openInMaps}: ${collegeDetails.official_name}`}
                      className="inline-flex items-start gap-1.5 hover:text-cyan-400 transition-colors group/modalloc"
                    >
                      <MapPin className="w-4 h-4 text-cyan-400 shrink-0 mt-0.5" />
                      <span className="underline decoration-cyan-500/30 underline-offset-2 group-hover/modalloc:decoration-cyan-400">
                        {collegeDetails.address || `${translateDistrict(collegeDetails.district)}, ${t.common.karnataka}`}
                      </span>
                      <ExternalLink className="w-3.5 h-3.5 shrink-0 mt-0.5 opacity-60 group-hover/modalloc:opacity-100" />
                    </a>
                    <span>•</span>
                    <span>{t.explorer.affiliationLabel} {collegeDetails.affiliation || 'VTU'}</span>
                    {getSafeWebsiteUrl(collegeDetails.official_website) && (
                      <>
                        <span>•</span>
                        <a
                          href={getSafeWebsiteUrl(collegeDetails.official_website) || '#'}
                          target="_blank"
                          rel="noopener noreferrer"
                          className="inline-flex items-center gap-1 text-emerald-400 hover:text-emerald-300 font-semibold transition-colors"
                        >
                          <Globe className="w-3.5 h-3.5 shrink-0" />
                          <span className="underline underline-offset-2">{t.explorer.officialWebsite}</span>
                          <ExternalLink className="w-3 h-3 shrink-0" />
                        </a>
                      </>
                    )}
                  </div>

                  {(collegeDetails.placement_rate != null || collegeDetails.median_salary != null) && (
                    <div className="mt-4 p-3.5 rounded-2xl bg-slate-950/70 border border-slate-800">
                      <div className="text-[11px] font-bold text-amber-300 flex items-center gap-1.5 mb-2">
                        <Award className="w-3.5 h-3.5 text-amber-400" />
                        <span>{t.explorer.nirfPlacementTitle}</span>
                      </div>
                      <div className="grid grid-cols-2 gap-3 text-xs">
                        <div>
                          <span className="text-[10px] text-slate-400 block">{t.explorer.placementRateLabel}</span>
                          <span className="font-mono font-bold text-emerald-400 text-sm">
                            {collegeDetails.placement_rate != null ? `${collegeDetails.placement_rate.toFixed(1)}%` : '—'}
                          </span>
                        </div>
                        <div>
                          <span className="text-[10px] text-slate-400 block">{t.explorer.medianSalaryLabel}</span>
                          <span className="font-mono font-bold text-cyan-300 text-sm">
                            {collegeDetails.median_salary != null ? `₹${collegeDetails.median_salary.toFixed(2)} ${t.explorer.lpaSuffix}` : '—'}
                          </span>
                        </div>
                      </div>
                    </div>
                  )}
                </div>

                {/* Branches & Offerings Matrix Table */}
                <div>
                  <h3 className="text-sm font-bold text-white mb-3 flex items-center gap-2">
                    <Table className="w-4 h-4 text-cyan-400" />
                    <span>{t.explorer.seatMatrixTitle}</span>
                  </h3>

                  <div className="overflow-x-auto rounded-2xl border border-slate-800">
                    <table className="w-full text-left text-xs">
                      <thead className="bg-slate-950 text-slate-400 border-b border-slate-800">
                        <tr>
                          <th className="py-2.5 px-3 font-semibold">{t.explorer.colBranchCode}</th>
                          <th className="py-2.5 px-3 font-semibold">{t.explorer.colBranchName}</th>
                          <th className="py-2.5 px-3 font-semibold">{t.explorer.colTotalIntake}</th>
                          <th className="py-2.5 px-3 font-semibold text-right">{t.explorer.colKeaGovtSeats}</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-800/60 bg-slate-900/60">
                        {collegeDetails.branches.map((b) => (
                          <tr key={b.branch_id} className="hover:bg-slate-800/40 transition-colors">
                            <td className="py-2.5 px-3 font-mono font-bold text-cyan-300">{b.branch_code}</td>
                            <td className="py-2.5 px-3 text-slate-200 font-medium">{translateBranch(b.normalized_name || b.branch_name)}</td>
                            <td className="py-2.5 px-3 text-slate-400 font-mono">{b.total_intake || '-'}</td>
                            <td className="py-2.5 px-3 text-right font-mono font-bold text-emerald-400">
                              {b.govt_seats ? b.govt_seats : '-'}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>

                {/* Statutory Note */}
                <div className="p-4 rounded-2xl bg-slate-950/80 border border-slate-800 text-[11px] text-slate-400 flex items-center gap-2">
                  <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0" />
                  <span>{t.explorer.verifiedNote}</span>
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
