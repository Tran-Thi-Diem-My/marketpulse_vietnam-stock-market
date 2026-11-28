export interface EvidenceNode {
  operator:string;state:'TRUE'|'FALSE'|'NOT_EVALUABLE';label?:string;field?:string;thresholdField?:string|null;
  thresholdLabel?:string|null;left?:number|null;right?:number|null;children?:EvidenceNode[];inputs?:Record<string,number|null>;neutralBounds?:Record<string,number>;
}
export interface RegimeExplanation {
  board:string;tradingDate:string;title:string;publishedRegime:string;recomputedRegime:string;summary:string;shortSummary:string;classificationReason:string;selectedRule:string|null;
  rules:Array<EvidenceNode&{regime:string;priority:number}>;
  quality:{pass:boolean;coveragePct:number|null;minimumCoveragePct:number;validStocks:number|null;minimumValidStocks:number;missingCoreFeatures:string[]};
  signals:{supporting:EvidenceNode[];contradicting:EvidenceNode[];notSupporting:EvidenceNode[];unavailable:EvidenceNode[]};
  values:Record<string,number|null>;
  benchmark:{symbol:string;board:string;returnPct:number|null;ewReturnPct:number|null;gapPercentagePoints:number|null;indicatorScope:string;caveat:string};
  quietDimensions:{volatility:string;liquidity:string;direction:string;directionSignals:Array<{field:string;value:number|null;neutralBound:number;direction:string}>};
  validation:{ruleConsistency:string;financialInterpretation:string;independentEconomicValidation:string;note:string};
  chart:Array<{date:string;benchmarkReturnPct:number|null;netBreadthPct:number|null;ewReturnPct:number|null;liquidityRatio:number|null;tradingValueBillion:number|null;previousMa20Billion:number|null}>;
  config:Record<string,number>;source:{dataset:string;release:string;file:string;configuration:string;availableDates:string[]};
}
export interface RegimeCases {
  source:{dataset:string;release:string;confirmedThrough:string};caseCount:number;publishedSessionsVerified:number;limitation:string;
  cases:Array<{id:string;selectionPolicy:string;explanation:RegimeExplanation;verification:{calculation:string;ruleConsistency:string;financialInterpretation:string}}>;
  contradictionStatistics:Array<{regime:string;total:number;withContradictions:number;sharePct:number|null}>;
}
