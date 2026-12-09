import React, { useState } from 'react';
import {
  MapPin,
  Bookmark,
  CheckCircle2,
  AlertCircle,
  Sparkles,
  Award,
  ChevronDown,
  ChevronUp,
  Scale,
  ShieldCheck,
  TrendingUp,
  Check
} from 'lucide-react';
import { RecommendationItem } from '../types';
import { api } from '../services/api';
import { useAuth } from '../context/AuthContext';
import { useTranslation } from '../i18n/useTranslation';

interface CollegeCardProps {
  item: RecommendationItem;
  rankIndex: number;
  annualBudget?: number;
  isSaved?: boolean;
  onSaveToggle?: (saved: boolean) => void;
  onCompareToggle?: (item: RecommendationItem) => void;
  isComparing?: boolean;
}

export const CollegeCard: React.FC<CollegeCardProps> = ({
  item,
  rankIndex,
  annualBudget,
  isSaved = false,
  onSaveToggle,
  onCompareToggle,
  isComparing = false
}) => {
  const { user } = useAuth();
  const {
    t,
    translateBranch,
    translateDistrict,
    translateConfidence,
    translateRound,
    translateDataSource,
    formatRecommendationExplanation
  } = useTranslation();
  const [saved, setSaved] = useState(isSaved);
  const [saving, setSaving] = useState(false);
  const [expandedExplanation, setExpandedExplanation] = useState(false);

  const formatCurrency = (val: number) => {
    return '₹' + Math.round(val).toLocaleString('en-IN');
  };

  const handleSave = async () => {
    if (!user) {
      alert(t.collegeCard.loginToSave);
      return;
    }
    setSaving(true);
    try {
      await api.saveCollege(item.college_id, item.branch_id);
      setSaved(true);
      if (onSaveToggle) onSaveToggle(true);
    } catch (e: any) {
      alert(e.message || t.collegeCard.failedSave);
    } finally {
      setSaving(false);
    }
  };

  // Rank safety calculations
  const rankBuffer = Math.round(item.historical_cutoff_rank - item.student_rank);
  const isSafe = rankBuffer >= 0;

  return (
    <div className="glass-card rounded-2xl bg-slate-900/75 backdrop-blur-xl border border-slate-800/90 hover:border-cyan-500/40 hover:shadow-[0_16px_40px_rgba(6,182,212,0.15)] transition-all duration-300 overflow-hidden flex flex-col group">
      {/* Top Accent Gradient Bar */}
      <div className={`h-1.5 w-full ${isSafe ? 'bg-gradient-to-r from-emerald-500 via-teal-400 to-cyan-500' : 'bg-gradient-to-r from-amber-500 via-orange-400 to-yellow-500'}`} />

      {/* Card Header Bar */}
      <div className="p-5 pb-4 border-b border-slate-800/70 flex items-start justify-between gap-3">
        <div className="flex items-start gap-3.5">
          {/* Rank Number Badge */}
          <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-blue-600/30 via-cyan-500/20 to-indigo-600/30 border border-cyan-500/30 text-cyan-300 font-extrabold flex items-center justify-center text-sm shrink-0 shadow-inner mt-0.5">
            #{rankIndex}
          </div>

          <div>
            <div className="flex items-center gap-2 flex-wrap mb-1">
              <span className="text-[11px] font-mono font-bold text-slate-400 bg-slate-800/80 border border-slate-700/80 px-2 py-0.5 rounded-md">
                {t.collegeCard.keaPrefix} {item.college_code}
              </span>

              {/* Confidence Badge */}
              <span
                className={`text-[11px] font-semibold px-2.5 py-0.5 rounded-full flex items-center gap-1.5 ${
                  isSafe ? 'badge-within-cutoff' : 'badge-competitive'
                }`}
              >
                <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
                <span>{translateConfidence(item.confidence_label)}</span>
              </span>

              {item.nirf_rank && (
                <span className="text-[11px] font-semibold bg-amber-950/40 text-amber-300 border border-amber-500/30 px-2 py-0.5 rounded-full flex items-center gap-1">
                  <Award className="w-3 h-3 text-amber-400" />
                  {t.collegeCard.nirfPrefix}{item.nirf_rank}
                </span>
              )}

              {item.placement_rate != null && (
                <span className="text-[11px] font-semibold bg-emerald-950/40 text-emerald-300 border border-emerald-500/30 px-2 py-0.5 rounded-full">
                  {item.placement_rate.toFixed(1)}{t.collegeCard.placedSuffix}
                </span>
              )}

              {item.median_salary != null && (
                <span className="text-[11px] font-semibold bg-cyan-950/40 text-cyan-300 border border-cyan-500/30 px-2 py-0.5 rounded-full">
                  ₹{item.median_salary.toFixed(2)} {t.collegeCard.medianSuffix}
                </span>
              )}
            </div>

            <h3 className="text-base sm:text-lg font-bold text-white group-hover:text-cyan-300 transition-colors leading-snug">
              {item.college_name}
            </h3>

            <div className="flex items-center gap-1.5 text-xs text-slate-400 mt-1">
              <MapPin className="w-3.5 h-3.5 text-cyan-400 shrink-0" />
              <span>{translateDistrict(item.district)}, {t.collegeCard.karnataka}</span>
            </div>
          </div>
        </div>

        {/* Action Controls */}
        <div className="flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={() => onCompareToggle && onCompareToggle(item)}
            className={`px-3 py-2 rounded-xl text-xs font-semibold border flex items-center gap-1.5 transition-all ${
              isComparing
                ? 'bg-blue-600 text-white border-blue-500 shadow-md shadow-blue-500/20'
                : 'border-slate-800 text-slate-300 bg-slate-800/50 hover:bg-slate-800 hover:text-white hover:border-slate-700'
            }`}
            title={t.collegeCard.compareTooltip}
          >
            <Scale className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">{isComparing ? t.collegeCard.comparing : t.collegeCard.compare}</span>
          </button>

          <button
            type="button"
            onClick={handleSave}
            disabled={saved || saving}
            className={`p-2 rounded-xl text-xs font-medium border transition-all ${
              saved
                ? 'bg-teal-950/50 text-teal-300 border-teal-500/40 shadow-xs cursor-default'
                : 'border-slate-800 text-slate-400 bg-slate-800/50 hover:text-teal-300 hover:bg-slate-800 hover:border-teal-500/30'
            }`}
            title={saved ? t.collegeCard.savedTooltip : t.collegeCard.saveTooltip}
          >
            <Bookmark className={`w-4 h-4 ${saved ? 'fill-teal-400 text-teal-400' : ''}`} />
          </button>
        </div>
      </div>

      {/* Recommended Branch Highlight Banner */}
      <div className="px-5 py-3 bg-slate-950/60 border-b border-slate-800/60 flex flex-col sm:flex-row sm:items-center justify-between gap-2">
        <div>
          <span className="text-[10px] font-bold text-cyan-400 uppercase tracking-widest block">
            {t.collegeCard.recommendedBranch}
          </span>
          <span className="text-sm sm:text-base font-bold text-white flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-cyan-400 shrink-0"></span>
            {translateBranch(item.normalized_branch_name)}
          </span>
        </div>
        <div className="flex items-center gap-3 text-xs">
          <span className="px-2 py-0.5 rounded-md bg-slate-800 text-slate-300 border border-slate-700">
            {t.collegeCard.categoryLabel} <strong className="text-amber-300">{item.category}</strong>
          </span>
          <span className="text-slate-400 text-[11px]">
            {translateRound(item.counselling_round)}, {item.examination_year}
          </span>
        </div>
      </div>

      {/* Visual Rank Safety Gauge Bar */}
      <div className="px-5 py-3.5 bg-slate-900/40 border-b border-slate-800/60">
        <div className="flex items-center justify-between text-xs mb-1.5 gap-2 flex-wrap">
          <span className="text-slate-400 font-medium flex items-center gap-1">
            <TrendingUp className="w-3.5 h-3.5 text-cyan-400" />
            {t.collegeCard.cutoffDeltaTitle}
          </span>
          {isSafe ? (
            <span className="text-emerald-400 font-bold text-[11px] bg-emerald-950/40 border border-emerald-500/30 px-2 py-0.5 rounded-md flex items-center gap-1">
              <Check className="w-3 h-3" />
              +{rankBuffer.toLocaleString('en-IN')} {t.collegeCard.rankBufferLabel}
            </span>
          ) : (
            <span className="text-amber-400 font-bold text-[11px] bg-amber-950/40 border border-amber-500/30 px-2 py-0.5 rounded-md flex items-center gap-1">
              <AlertCircle className="w-3 h-3" />
              {Math.abs(rankBuffer).toLocaleString('en-IN')} {t.collegeCard.rankMarginLabel}
            </span>
          )}
        </div>

        {/* Gauge bar */}
        <div className="rank-gauge-track">
          <div
            className={isSafe ? 'rank-gauge-fill-safe' : 'rank-gauge-fill-competitive'}
            style={{ width: `${Math.min(100, Math.max(10, (item.student_rank / (item.historical_cutoff_rank || 1)) * 100))}%` }}
          />
        </div>

        <div className="flex justify-between text-[10px] text-slate-400 mt-1">
          <span>{t.collegeCard.studentRank} <strong className="text-slate-200">{item.student_rank.toLocaleString('en-IN')}</strong></span>
          <span>{t.collegeCard.officialKeaCutoff} <strong className="text-slate-200">{Math.round(item.historical_cutoff_rank).toLocaleString('en-IN')}</strong></span>
        </div>
      </div>

      {/* Financial Breakdown Grid */}
      <div className="p-5 grid grid-cols-2 sm:grid-cols-3 gap-3.5 text-xs">
        {/* Historical Cutoff */}
        <div className="bg-slate-950/60 p-3 rounded-xl border border-slate-800/80">
          <span className="text-slate-400 text-[11px] block">{t.collegeCard.keaClosingRank}</span>
          <span className="text-base sm:text-lg font-bold text-white mt-0.5 block font-mono">
            {Math.round(item.historical_cutoff_rank).toLocaleString('en-IN')}
          </span>
          <span className="text-[10px] text-cyan-400 font-medium">
            {t.collegeCard.categoryPrefix} {item.category}
          </span>
        </div>

        {/* Annual Tuition & Fees */}
        <div className="bg-slate-950/60 p-3 rounded-xl border border-slate-800/80">
          <span className="text-slate-400 text-[11px] block">{t.collegeCard.annualGovtTuition}</span>
          <span className="text-base sm:text-lg font-bold text-emerald-400 mt-0.5 block font-mono">
            {formatCurrency(item.estimated_tuition_fee + item.estimated_mandatory_fees)}
          </span>
          <span className="text-[10px] text-slate-400 font-medium">
            {t.collegeCard.keaQuotaStructure}
          </span>
        </div>

        {/* Total Estimated Cost */}
        <div className="bg-slate-950/60 p-3 rounded-xl border border-slate-800/80 col-span-2 sm:col-span-1">
          <span className="text-slate-400 text-[11px] block">{t.collegeCard.totalLivingTuition}</span>
          <span className="text-base sm:text-lg font-bold text-cyan-300 mt-0.5 block font-mono">
            {formatCurrency(item.estimated_annual_cost)}
          </span>
          <span className="text-[10px] text-emerald-400 flex items-center gap-1 font-medium">
            <CheckCircle2 className="w-3 h-3" /> {t.collegeCard.fitsBudget}
          </span>
        </div>
      </div>

      {/* Explainability Accordion Banner */}
      <div className="px-5 pb-5 mt-auto">
        <div className="bg-slate-950/80 border border-slate-800/90 hover:border-slate-700/80 rounded-xl p-3.5 text-xs transition-colors">
          <div
            className="flex items-center justify-between cursor-pointer select-none"
            onClick={() => setExpandedExplanation(!expandedExplanation)}
          >
            <div className="flex items-center gap-2 font-bold text-cyan-300">
              <Sparkles className="w-3.5 h-3.5 text-amber-400 shrink-0" />
              <span>{t.collegeCard.auditableRationale}</span>
            </div>
            <button type="button" className="text-cyan-400 hover:text-cyan-300 text-[11px] flex items-center gap-1 font-semibold">
              <span>{expandedExplanation ? t.collegeCard.hide : t.collegeCard.explain}</span>
              {expandedExplanation ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
            </button>
          </div>

          <p className={`mt-2 leading-relaxed text-slate-300 ${expandedExplanation ? '' : 'line-clamp-2'}`}>
            {formatRecommendationExplanation(item, annualBudget)}
          </p>

          <div className="mt-2.5 pt-2 border-t border-slate-800/80 flex items-center justify-between gap-2 flex-wrap text-[11px] text-slate-400">
            <span className="flex items-center gap-1">
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
              {t.collegeCard.sourcePrefix} {translateDataSource(item.data_source)}
            </span>
            <div className="flex items-center gap-1 font-semibold text-slate-200">
              <span>{t.collegeCard.matchScore}</span>
              <span className="px-1.5 py-0.5 rounded bg-blue-950 text-blue-300 border border-blue-800/60 font-mono">
                {item.ranking_score}/100
              </span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
