(function(root){
function calculate(data,id,s={}){
 const p=(s.price||0)/100,v=(s.volume||0)/100,c=(s.cost||0)/100,f=(s.fixed||0)/100;
 if(id==='cosco'){
 const b=data.model.cosco;
 const domestic=13.584646, international=179.615691, residual=b.shipping_revenue-international-domestic;
 const price=s.realized?p:p*data.model.annualElasticity,fx=s.fx===undefined?b.average_USD_CNY:s.fx;
 const revenue=(international*(1+price)*fx/b.average_USD_CNY+domestic+residual)*(1+v);
 const costs=b.equipment_cargo_cost*(1+v)*(1+c)+b.voyage_cost*(1+v)*(1+(s.voyage||0)/100)+b.vessel_cost*(1+f)+b.other_shipping_cost*(1+v)*(1+c);
 const pbt=revenue-costs+b.terminal_revenue-b.terminal_cost+b.elimination_revenue-b.elimination_cost+b.nonfinancial_PBT_bridge-b.finance_expense;
 const tax=Math.max(0,pbt)*b.tax/b.pbt,profit=(pbt-tax)*(1-b.minority_profit/b.total_profit);
 return {value:profit,base:b.profit_attributable,eps:profit/b.shares_actual_bn,pbt,revenue,costs,label:'歸母盈利 · RMB十億元'};
 }
 const b=data.model[id],vol=id==='yangming'?0:v, share=s.fixedShare===undefined?.5:s.fixedShare/100;
 const value=b.ebit+b.rateRevenue*((1+p)*(1+vol)-1)-b.cost*(1-share)*((1+vol)*(1+c)-1)-b.cost*share*f;
 return {value,base:b.ebit,label:b.label};
}
root.ShippingModel={calculate};if(typeof module!=='undefined')module.exports={calculate};
})(typeof window!=='undefined'?window:globalThis);
