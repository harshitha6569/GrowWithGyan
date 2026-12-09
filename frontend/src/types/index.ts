export interface User {
  id: number;
  full_name: string;
  email: string;
  phone?: string;
  role: 'student' | 'admin';
  preferred_language: 'en' | 'kn';
  created_at?: string;
}

export interface StudentProfile {
  id?: number;
  user_id?: number;
  puc_completion_year: number;
  kcet_rank: number | null;
  kcet_exam_year: number;
  category_code: string;
  annual_budget: number;
  budget_scope: 'tuition_only' | 'total_annual';
  preferred_branches: string[];
  preferred_districts: string[];
  willing_to_relocate: boolean;
  updated_at?: string;
}

export interface RecommendationItem {
  id?: number;
  college_id: number;
  college_code: string;
  college_name: string;
  district: string;
  branch_id: number;
  branch_code: string;
  branch_name: string;
  normalized_branch_name: string;
  student_rank: number;
  historical_cutoff_rank: number;
  category: string;
  examination_year: number;
  counselling_round: string;
  estimated_tuition_fee: number;
  estimated_mandatory_fees: number;
  estimated_hostel_fee: number;
  estimated_mess_fee: number;
  estimated_annual_cost: number;
  budget_status: string;
  confidence_label: 'Historically within cutoff' | 'Competitive option' | 'Needs further verification';
  ranking_score: number;
  nirf_rank?: number | null;
  placement_rate?: number | null;
  median_salary?: number | null;
  explanation: string;
  data_source: string;
  missing_data_warnings: string[];
}

export interface PredictResponse {
  run_id?: number;
  inputs: {
    kcet_rank: number;
    category: string;
    exam_year: number;
    annual_budget: number;
    budget_scope: string;
    preferred_branches: string[];
    preferred_districts: string[];
    willing_to_relocate: boolean;
  };
  total_eligible_found: number;
  recommendations: RecommendationItem[];
  explanation_summary: string;
  algorithm_info: {
    model_type: string;
    rank_rule: string;
    budget_rule: string;
    margin_pct: number;
    tie_breaker: string;
    data_source: string;
  };
}

export interface CollegeListItem {
  id: number;
  college_code: string;
  official_name: string;
  district: string;
  address?: string | null;
  college_type: string;
  affiliation: string;
  official_website?: string | null;
  nirf_rank?: number | null;
  placement_rate?: number | null;
  median_salary?: number | null;
  branches_count: number;
  min_govt_fee: number;
  min_closing_rank?: number | null;
}

export interface CollegeDetailResponse {
  id: number;
  college_code: string;
  official_name: string;
  district: string;
  address?: string | null;
  college_type: string;
  affiliation: string;
  official_website?: string | null;
  nirf_rank?: number | null;
  placement_rate?: number | null;
  median_salary?: number | null;
  accreditation?: string | null;
  verification_status: string;
  branches: Array<{
    branch_id: number;
    branch_code: string;
    branch_name: string;
    normalized_name: string;
    total_intake: number;
    govt_seats: number;
    comedk_seats: number;
    mgmt_seats: number;
    snq_seats: number;
  }>;
  fees: Array<{
    branch_name: string;
    tuition_fee: number;
    mandatory_annual_fees: number;
    hostel_fee: number;
    mess_fee: number;
    other_annual_cost: number;
    private_fee?: number | null;
    snq_fee?: number | null;
    total_estimated_annual: number;
  }>;
  sample_cutoffs: Array<{
    branch_code: string;
    branch_name: string;
    category: string;
    closing_rank: number;
    round: string;
    exam_year: number;
  }>;
}

export interface SavedCollegeItem {
  id: number;
  college_id: number;
  college_code: string;
  college_name: string;
  district: string;
  branch_id: number;
  branch_code: string;
  branch_name: string;
  govt_fee?: number;
  notes?: string;
  created_at: string;
}

export interface ChatMessage {
  id?: number;
  role: 'user' | 'assistant';
  message: string;
  intent?: string;
  source_mode?: 'database' | 'hybrid' | 'general_ai';
  created_at?: string;
}

export interface AIRecommendRequestPayload {
  prompt: string;
  district: string;
  quota_type: string;
  category: string;
  kcet_rank: number | null;
  comedk_rank: number | null;
  jee_rank: number | null;
  use_max_fee: boolean;
  max_fee: number;
  top_n: number;
  language: 'en' | 'kn';
}

export interface AIRecommendationCard {
  rank_order: number;
  program_id: string;
  college_id: number;
  college_code: string;
  college_name: string;
  district: string;
  college_type: string;
  branch_id: number;
  branch_code: string;
  branch_name: string;
  normalized_branch_name: string;
  tuition_fee: number;
  snq_fee?: number | null;
  private_fee?: number | null;
  total_annual_fee: number;
  quota_seats: number;
  snq_seats: number;
  closing_rank?: number | null;
  category_used: string;
  fit_score: number;
  confidence_label: string;
  explanation: string;
  data_source: string;
}

export interface AIRecommendResponse {
  total_matched: number;
  returned_count: number;
  detected_branches: string[];
  prefer_low_fee: boolean;
  prefer_snq: boolean;
  applied_filters: {
    district?: string;
    quota_type?: string;
    max_fee_inr?: number | null;
    category?: string;
    ranks?: Record<string, number>;
    candidate_count?: number;
  };
  summary: string;
  model_used: string;
  groq_pydantic_validated: boolean;
  recommendations: AIRecommendationCard[];
}
