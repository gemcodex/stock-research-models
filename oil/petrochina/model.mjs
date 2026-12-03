export const defaults={brent:80,stock:null,hkd:1.1,usd:7.1,discount:4.08,payout:45,resource:6,royalty:.8,tax:25};
export const base={earnings:161.671,oil:.948,domestic:.7803,realised:64.11,levy:2.360,shares:183.020977818,attribution:157.318/172.021};
export function levy(p){if(p<=65)return 0;if(p<=70)return(p-65)*.2;if(p<=75)return(p-65)*.25-.25;if(p<=80)return(p-65)*.3-.75;if(p<=85)return(p-65)*.35-1.5;return(p-65)*.4-2.5;}
export function calculate(s){
 const realised=s.brent-s.discount;
 const salesDelta=base.oil*(realised-base.realised)*s.usd;
 const resourceDelta=base.domestic*(realised-base.realised)*s.usd*s.resource/100;
 const royaltyDelta=base.domestic*(realised-base.realised)*s.usd*s.royalty/100;
 const windfall=base.domestic*levy(realised)*s.usd;
 const pretaxDelta=salesDelta-resourceDelta-royaltyDelta-windfall+base.levy;
 const earnings=base.earnings+pretaxDelta*(1-s.tax/100)*base.attribution;
 const eps=earnings/base.shares*s.hkd,annual=eps*10000,daily=annual/365;
 return{realised,salesDelta,resourceDelta,royaltyDelta,windfall,pretaxDelta,earnings,earningsHkd:earnings*s.hkd,eps,annual,daily,dividend:Math.max(0,daily)*s.payout/100,pe:s.stock>0&&eps>0?s.stock/eps:null,yield:s.stock>0?Math.max(0,eps)*s.payout/s.stock:null,production:1.8419/base.shares*10000};
}
export const history=[
 ['2022Q1',39.059,39.638],['2022Q2',43.329,50.001],['2022Q3',37.878,39.968],['2022Q4',29.109,41.290],
 ['2023Q1',43.630,44.121],['2023Q2',41.646,43.272],['2023Q3',46.375,47.169],['2023Q4',29.493,52.568],
 ['2024Q1',45.766,45.874],['2024Q2',43.036,45.912],['2024Q3',43.982,43.706],['2024Q4',31.892,37.795],
 ['2025Q1',46.807,46.562],['2025Q2',37.186,37.554],['2025Q3',42.286,42.758],['2025Q4',31.023,34.797],
 ['2026Q1',48.332,49.579],['2026Q2',55.602,55.954]
];
