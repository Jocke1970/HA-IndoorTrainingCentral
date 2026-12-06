/* HA-IndoorTrainingCentral: responsive Lovelace dashboard with legacy card alias. */
(() => {
  "use strict";
  const defs = {
    treadmill: {name:"Löpband", metrics:["speed_kmh","distance_km","elapsed_s","heart_rate_bpm","incline_percent","energy_kcal"],targets:["speed","incline"]},
    bike: {name:"Cykeltrainer",metrics:["power_w","cadence_rpm","speed_kmh","heart_rate_bpm","distance_km","elapsed_s","resistance_level"],targets:["power","resistance","incline"]},
    rower: {name:"Roddmaskin",metrics:["pace_s_per_500m","stroke_rate_spm","distance_km","stroke_count","elapsed_s","heart_rate_bpm","power_w"],targets:["resistance","power"]},
    heart_rate_monitor: {name:"Pulsband",metrics:[],targets:[]},
    headwind: {name:"Wahoo HEADWIND",metrics:[],targets:[]},
    auto: {name:"Träningsutrustning",metrics:[],targets:[]}
  };
  const label = {speed_kmh:"Hastighet",distance_km:"Distans",elapsed_s:"Tid",heart_rate_bpm:"Puls",
    incline_percent:"Lutning",energy_kcal:"Kalorier",power_w:"Effekt",cadence_rpm:"Kadens",
    resistance_level:"Motstånd",pace_s_per_500m:"Tempo/500 m",stroke_rate_spm:"Roddtag/min",
    stroke_count:"Roddtag",speed:"Hastighet (km/h)",incline:"Lutning/backe (%)",
    power:"ERG-effekt (W)",resistance:"Motstånd"};
  const units={speed_kmh:"km/h",distance_km:"km",heart_rate_bpm:"bpm",incline_percent:"%",
    energy_kcal:"kcal",power_w:"W",cadence_rpm:"rpm",stroke_rate_spm:"spm"};
  const esc=s=>String(s??"").replace(/[&<>"']/g,x=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[x]));
  const invalid=s=>s==null||["unknown","unavailable","none"].includes(s);
  class Card extends HTMLElement {
    setConfig(config){this.config=config||{};this.chosen=this.config.entry_id||null;this.fanSelected=this.config.headwind_entity||null;this.signature="";this.draw();}
    set hass(h){
      this.h=h;this.draw();
      if(h.callWS&&Date.now()-(this._lastSessionPoll||0)>3000){this._lastSessionPoll=Date.now();void this.sessionAction("status");}
      if(h.user?.is_admin&&!this._devicePreferenceRequested&&h.callWS){this._devicePreferenceRequested=true;void this.deviceManagerAction("list");}
      if(Date.now()-(this._lastCapturePoll||0)>5000){
        this._lastCapturePoll=Date.now();
        void this.refreshCapture();
      }
      if(Date.now()-(this._lastWorkoutPoll||0)>5000){
        this._lastWorkoutPoll=Date.now();
        void this.refreshWorkout();
      }
    }
    connectedCallback(){
      this._displayVisibilityHandler??=()=>{if(document.visibilityState==="visible"&&this.displayMode)void this.acquireWakeLock();};
      this._fullscreenHandler??=()=>{if(this._enteredFullscreen&&!document.fullscreenElement){this._enteredFullscreen=false;this.displayMode=false;void this.releaseWakeLock();this.paintViews();}};
      document.addEventListener("visibilitychange",this._displayVisibilityHandler);
      document.addEventListener("fullscreenchange",this._fullscreenHandler);
      if(!this._captureTimer)this._captureTimer=setInterval(()=>{
        void this.refreshCapture();
        void this.refreshWorkout();
        void this.sessionAction("status");
      },5000);
    }
    disconnectedCallback(){
      document.removeEventListener("visibilitychange",this._displayVisibilityHandler);
      document.removeEventListener("fullscreenchange",this._fullscreenHandler);
      this.displayMode=false;
      void this.releaseWakeLock();
      if(document.fullscreenElement===this)void document.exitFullscreen?.().catch(()=>{});
      if(this._captureTimer)clearInterval(this._captureTimer);
      this._captureTimer=null;
    }
    getCardSize(){return 6;}
    static getStubConfig(){return {};}
    collect(){
      const groups={};
      for(const [id,s] of Object.entries(this.h.states)){
        const a=s.attributes||{};
        if(!a.hfc_key||!a.hfc_metric)continue;
        (groups[a.hfc_key]??={})[a.hfc_metric]={...s,id};
      }
      return groups;
    }
    fans(){
      return Object.entries(this.h.states).filter(([id,s])=>id.startsWith("fan.")&&
        (s.attributes?.hfc_metric==="headwind_fan"||/headwind/i.test(s.attributes?.friendly_name||id)))
        .sort(([a,sa],[b,sb])=>Number(sb.attributes?.hfc_metric==="headwind_fan")-
          Number(sa.attributes?.hfc_metric==="headwind_fan")||a.localeCompare(b));
    }
    fanEntity(){
      const choices=this.fans();
      const selected=choices.find(([id])=>id===this.fanSelected);
      const g=this.collect()[this.chosen];
      const own=choices.find(([,s])=>s.attributes?.hfc_key&&s.attributes.hfc_key===g?.connected?.attributes?.hfc_key);
      return selected||own||choices[0]||null;
    }
    modeEntity(fan){
      if(!fan)return null;
      const key=fan.attributes?.hfc_key;
      if(!key)return null;
      return Object.entries(this.h.states).find(([id,s])=>id.startsWith("select.")&&
        s.attributes?.hfc_key===key&&s.attributes?.hfc_metric==="headwind_mode_select")||null;
    }
    value(group,key){const s=group[key]?.state;return invalid(s)?null:s;}
    moving(group){
      if(this.deviceType(group)!=="treadmill"||this.value(group,"connected")!=="on")return false;
      if(["paused","stopped","safety_stop","reset"].includes(this.value(group,"session_status")))return false;
      const speed=Number(this.value(group,"speed_kmh"));
      return Number.isFinite(speed)&&speed>0.2;
    }
    connectionStatus(group){
      const connected=this.value(group,"connected");
      if(connected==="on"){
        // Q5 sends treadmill speed but does not always send FTMS status.
        // Display observed movement immediately even if backend status is stale.
        const status=this.moving(group)?"running":this.value(group,"session_status");
        const descriptions={ready:"Redo",running:"Pass pågår",paused:"Pausad",
          stopped:"Stoppad",safety_stop:"Säkerhetsstopp",diagnostic:"Diagnostik",
          disconnected:"",unknown:"",reset:"Återställd"};
        const detail=status&&status in descriptions?descriptions[status]:(status||"");
        return {kind:"connected",label:"Ansluten",detail};
      }
      if(connected==="off")return {kind:"disconnected",label:"Frånkopplad",detail:""};
      return {kind:"unknown",label:"Status okänd",detail:""};
    }
    deviceName(group){
      return Object.values(group||{}).find(s=>s.attributes?.hfc_device_name)?.attributes?.hfc_device_name||"Okänd enhet";
    }
    deviceType(group){
      const raw=this.value(group,"machine_type");
      if(raw&&raw!=="auto"&&defs[raw])return raw;
      const name=this.deviceName(group).toUpperCase();
      if(group?.headwind_fan||name.includes("HEADWIND"))return "headwind";
      if(name.includes("TACX")||name.includes("FLUX"))return "bike";
      if(name.includes("WP5000")||name.includes("RODD"))return "rower";
      if(name.includes("Q5-")||name.includes("LÖPBAND")||
          name.includes("TREADMILL")||name.includes("WALKING PAD"))return "treadmill";
      return "auto";
    }
    visibleDeviceIds(groups){
      const keys=Object.keys(groups);
      const fitness=keys.filter(id=>!["headwind","heart_rate_monitor"].includes(this.deviceType(groups[id])));
      // Existing dedicated HEADWIND dashboards remain selectable.
      const standalone=this.config?.entry_id&&groups[this.config.entry_id]&&
        this.deviceType(groups[this.config.entry_id])==="headwind";
      if(standalone)return [this.config.entry_id];
      const chosen=fitness.length?fitness:keys.filter(id=>this.deviceType(groups[id])!=="heart_rate_monitor");
      const rank={treadmill:0,bike:1,rower:2,auto:3,headwind:4};
      return chosen.sort((a,b)=>
        (rank[this.deviceType(groups[a])]??9)-(rank[this.deviceType(groups[b])]??9)||
        this.deviceName(groups[a]).localeCompare(this.deviceName(groups[b]),"sv"));
    }
    quickTarget(group,kind,direction){
      // Test controls can be used without standing on the belt, but the motor
      // must first be started and live FTMS telemetry must confirm movement.
      if(this.deviceType(group)!=="treadmill"||this.value(group,"connected")!=="on"||
          this.value(group,"armed")!=="on"||!this.moving(group)||
          !["speed","incline"].includes(kind)||![1,-1].includes(direction)||
          ["safety_stop","paused"].includes(this.value(group,"session_status")))return null;
      const entity=group["target_"+kind];
      const sensor=group[kind==="speed"?"speed_kmh":"incline_percent"];
      if(!entity||invalid(entity.state)||!sensor||invalid(sensor.state))return null;
      const current=Number(sensor.state);
      const min=Number(entity.attributes?.min), max=Number(entity.attributes?.max);
      const resolution=Number(entity.attributes?.step);
      const delta=kind==="speed"?0.5:1;
      if(![current,min,max,resolution].every(Number.isFinite)||
          min>max||resolution<=0||resolution>delta+1e-6)return null;
      // For example Q5 can advertise a minimum nonzero treadmill speed.
      // First + from zero must choose that legal minimum, not 0.1 km/h.
      const raw=direction>0?Math.max(current+delta,min):Math.min(current-delta,max);
      if(raw<min-1e-6||raw>max+1e-6)return null;
      const ticks=direction>0?Math.ceil((raw-min)/resolution-1e-6):
        Math.floor((raw-min)/resolution+1e-6);
      const next=Number((min+ticks*resolution).toFixed(4));
      if(next<min-1e-6||next>max+1e-6||
          (direction>0?next<=current+1e-6:next>=current-1e-6))return null;
      return {value:next,entity_id:entity.id};
    }
    display(group,key){
      const raw=this.value(group,key);
      if(raw===null)return "–";
      if(key==="elapsed_s"){
        const s=Math.max(0,Math.floor(Number(raw)||0));
        return [Math.floor(s/3600),Math.floor(s%3600/60),s%60].map(x=>String(x).padStart(2,"0")).join(":");
      }
      if(key==="pace_s_per_500m"){const v=Math.round(Number(raw));return v>0?Math.floor(v/60)+":"+String(v%60).padStart(2,"0"):"–";}
      const n=Number(raw);
      return Number.isFinite(n)?n.toLocaleString("sv-SE",{maximumFractionDigits:2}):raw;
    }
    styleText(){return [
      ":host{display:block;color:var(--primary-text-color);container-type:inline-size}",
      "ha-card{border-radius:16px;overflow:hidden}",
      ".root{padding:20px;display:grid;gap:14px}",
      ".itc-brand{display:flex;align-items:center;gap:9px;margin-bottom:4px}.itc-brand img{width:38px;height:38px;object-fit:contain}.itc-history-row{display:flex;align-items:flex-start;gap:10px;padding:10px 0;border-bottom:1px solid var(--divider-color)}.itc-history-row>ha-icon{margin-top:3px}.itc-history-row>div{flex:1;min-width:0}.itc-history-row small{color:var(--secondary-text-color);display:block}.itc-history-row details{margin-top:6px}",
      ".root button.itc-green{background:#21853e;color:white;border-color:#21853e}.root button.itc-red{background:#b93232;color:white;border-color:#b93232}.root button:disabled{opacity:.55}.itc-device{display:flex;align-items:center;gap:10px;padding:8px 0}.itc-device span{flex:1;min-width:0}.itc-device small{display:block;color:var(--secondary-text-color);font-weight:400}.itc-device.disconnected{color:var(--disabled-text-color,#888)}.itc-device.disconnected strong{font-weight:400}.itc-device.connected{color:var(--primary-text-color);font-weight:700}.itc-device.connected .itc-link{color:var(--success-color,#21853e)}.itc-pending{color:var(--primary-color);font-weight:600}",
      ".head{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}",
      ".device-nav{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,145px),1fr));gap:9px}",
      ".device-tab{display:flex;align-items:flex-start;gap:9px;text-align:left;min-width:0;padding:12px;border:1px solid var(--divider-color);border-radius:11px;background:var(--card-background-color);transition:border-color .15s,background .15s}",
      ".device-tab.is-selected{border:2px solid var(--primary-color);padding:11px;background:var(--card-background-color)}",
      ".device-tab.is-connected{background:color-mix(in srgb,var(--success-color,#16a34a) 14%,var(--card-background-color));border-color:var(--success-color,#16a34a)}.device-tab.is-connected.is-selected{border-color:var(--primary-color)}[data-live-training][hidden],[data-offline-training][hidden],[data-machine-content][hidden]{display:none!important}.device-tab:focus-visible{outline:2px solid var(--primary-color);outline-offset:2px}",
      ".device-tab-icon{font-size:20px;line-height:1.2;flex:0 0 24px}",
      ".device-tab-body{display:grid;gap:3px;min-width:0;flex:1}",
      ".device-tab-title{font-size:13px;font-weight:700;line-height:1.3}",
      ".device-tab-name{font-size:11px;color:var(--secondary-text-color);overflow-wrap:anywhere;line-height:1.25}",
      ".device-tab-status{display:flex;gap:5px;align-items:center;font-size:11px;color:var(--secondary-text-color);line-height:1.3;flex-wrap:wrap}",
      ".device-tab-status .connection-dot{width:8px;height:8px;flex-basis:8px}",
      ".device-tab-status-text{flex:1;min-width:0}",
      ".kicker{font-weight:750;letter-spacing:.06em;font-size:11px;color:var(--secondary-text-color)}",
      "h2{margin:3px 0;font-size:23px}h3{margin:0 0 8px;font-size:16px}",
      ".machine-heading{display:flex;align-items:center;gap:8px}",
      ".machine-runner{display:inline-block;font-size:21px;line-height:1;transform-origin:center}",
      ".machine-runner.is-moving,.device-tab-icon.is-moving{animation:itc-run .32s ease-in-out infinite alternate}",
      "@keyframes itc-run{0%{transform:translateY(2px) rotate(-18deg)}100%{transform:translateY(-5px) rotate(18deg)}}",
      "@media (prefers-reduced-motion:reduce){.machine-runner.is-moving,.device-tab-icon.is-moving{animation:none;outline:2px solid currentColor;border-radius:4px}}",
      ".sub,.foot{font-size:12px;color:var(--secondary-text-color)}",
      ".connection-status{display:inline-flex;align-items:center;gap:7px;flex-wrap:wrap}",
      ".connection-dot{width:9px;height:9px;display:inline-block;flex:0 0 9px;border-radius:50%;background:var(--secondary-text-color);opacity:.8}",
      ".connection-dot.is-connected{background:var(--success-color,#2e9d58);opacity:1;box-shadow:0 0 0 2px color-mix(in srgb,var(--success-color,#2e9d58) 18%,transparent)}",
      ".connection-dot.is-disconnected{background:var(--secondary-text-color);opacity:.6}",
      ".connection-dot.is-unknown{background:var(--warning-color,#e7a12a);opacity:1}",
      ".connection-detail:not(:empty)::before{content:'·';margin-right:7px;color:var(--secondary-text-color)}",
      "select,input{font:inherit;color:var(--primary-text-color);background:var(--card-background-color);border:1px solid var(--divider-color);border-radius:9px;padding:9px;box-sizing:border-box;min-width:0}",
      ".stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,145px),1fr));gap:9px}",
      ".tile{padding:12px;border-radius:12px;background:var(--secondary-background-color)}",
      ".label{font-size:12px;color:var(--secondary-text-color)}",
      ".val{font-size:26px;font-weight:750;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}",
      ".unit{font-size:11px;color:var(--secondary-text-color)}",
      ".panel{border:1px solid var(--divider-color);padding:14px;border-radius:12px}",
      ".capture summary,.workout summary{cursor:pointer;font-size:14px;font-weight:650}",
      ".workout-content{display:grid;gap:12px;margin-top:12px}",
      ".workout-history{display:grid;gap:8px}",
      ".workout-row{border:1px solid var(--divider-color);border-radius:8px;padding:10px;font-size:12px}",
      ".workout-row strong{display:block;font-size:13px;margin-bottom:3px}",
      ".workout-note{font-size:12px;color:var(--secondary-text-color);overflow-wrap:anywhere}",
      ".capture summary:focus-visible{outline:2px solid var(--primary-color);outline-offset:3px}",
      ".capture-content{display:grid;gap:10px;margin-top:12px}",
      ".capture-detail{font-size:12px;color:var(--secondary-text-color)}",
      ".capture .actions button{flex:1 1 140px}",
      ".actions,.targetrow{display:flex;gap:8px;flex-wrap:wrap}",
      "button{font:inherit;font-size:13px;cursor:pointer;color:var(--primary-text-color);background:var(--secondary-background-color);border:1px solid var(--divider-color);border-radius:9px;padding:10px}",
      "button:disabled,input:disabled{opacity:.4;cursor:not-allowed}",
      ".danger{color:var(--error-color);border-color:var(--error-color)}",
      ".view-nav{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;margin:12px 0}.view-nav button{min-height:44px;padding:8px 4px}.view-nav button[aria-pressed=true]{border-color:var(--primary-color);color:var(--primary-color);font-weight:700}[data-view-panel][hidden]{display:none!important}:host(:fullscreen){overflow:auto;background:var(--primary-background-color);color:var(--primary-text-color)}.display-mode .device-nav,.display-mode .kicker{display:none}.display-mode{min-height:0}.display-mode .tile{padding:10px}.display-mode .val{font-size:clamp(24px,6vw,42px)}.display-mode .stats{grid-template-columns:repeat(2,minmax(0,1fr))}.controls{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,220px),1fr));gap:12px;margin-top:15px}",
      ".target{display:grid;gap:6px;font-size:12px}",
      ".targetrow input{flex:1 1 100px;width:80px;min-width:0}",
      ".ftms-test{display:grid;gap:12px;margin-top:12px}",
      ".ftms-transport{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}",
      ".ftms-transport button{min-width:0;min-height:44px;font-weight:650}",
      ".ftms-step-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}",
      ".ftms-step-box{border:1px solid var(--divider-color);border-radius:11px;padding:12px;display:grid;gap:8px;min-width:0}",
      ".ftms-step-title{font-size:13px;font-weight:650}",
      ".ftms-step-values{font-size:11px;color:var(--secondary-text-color)}",
      ".ftms-step-actions{display:grid;grid-template-columns:minmax(0,1fr) minmax(65px,1.7fr) minmax(0,1fr);align-items:center;gap:7px}",
      ".ftms-step-actions button{font-size:22px;font-weight:750;min-width:0;min-height:48px}",
      ".ftms-step-display{text-align:center;font-size:12px;white-space:nowrap;min-width:0}",
      ".ftms-step-box [data-step-value]{font-size:20px;font-weight:700;color:var(--primary-text-color)}",
      ".ftms-lock{font-size:12px;color:var(--secondary-text-color);font-weight:600}",
      ".ftms-advanced{margin-top:5px;border-top:1px solid var(--divider-color);padding-top:10px}",
      ".ftms-advanced summary{cursor:pointer;font-size:12px;font-weight:650}",
      ".ftms-note{font-size:12px;color:var(--secondary-text-color)}",
      ".note,.message{margin:8px 0;font-size:12px;color:var(--secondary-text-color)}",
      ".foot{display:flex;justify-content:space-between;gap:12px}",
      ".fan-line{display:flex;align-items:center;gap:12px;flex-wrap:wrap}",
      ".fan-percent{font-size:23px;font-weight:750}",
      ".fan-line select{max-width:210px;flex:1 1 150px}",
      ".fan-note{font-size:12px;color:var(--secondary-text-color);margin:4px 0}",
      "@container (max-width:540px){.root{padding:12px}.head{display:grid;gap:10px}.device-nav{grid-template-columns:repeat(2,minmax(0,1fr))}.device-tab{padding:10px;gap:6px}.device-tab.is-selected{padding:9px}.device-tab-icon{font-size:18px;flex-basis:20px}.stats{grid-template-columns:repeat(2,minmax(0,1fr))}.val{font-size:22px}.controls{grid-template-columns:1fr}.actions button{flex:1}}",
      "@media (orientation:landscape) and (min-width:600px){.display-mode .stats{grid-template-columns:repeat(3,minmax(0,1fr))}.display-mode .val{font-size:clamp(22px,4vw,36px)}}",
      "@container (max-width:400px){.ftms-step-grid{grid-template-columns:1fr}}",
      "@container (max-width:300px){.device-nav{grid-template-columns:1fr}.ftms-transport{grid-template-columns:1fr}}"
    ].join("");}
    shell(key,type,groups){
      const d=defs[type]||defs.auto;
      const icons={treadmill:"🏃",bike:"🚴",rower:"🚣",auto:"🏋️",headwind:"💨"};
      const tabs=this.visibleDeviceIds(groups).map(id=>{
        const group=groups[id],kind=this.deviceType(group),conn=this.connectionStatus(group);
        const title=defs[kind]?.name||defs.auto.name;
        return '<button type="button" class="device-tab'+(id===key?' is-selected':'')+
          '" data-device-key="'+esc(id)+'" aria-pressed="'+(id===key?'true':'false')+
          '" aria-label="'+esc(title+": "+this.deviceName(group)+", "+conn.label+(conn.detail?", "+conn.detail:""))+'">'+
          '<span class="device-tab-icon'+(this.moving(group)?' is-moving':'')+
          '" aria-hidden="true">'+icons[kind]+'</span>'+
          '<span class="device-tab-body"><span class="device-tab-title">'+esc(title)+'</span>'+
          '<span class="device-tab-name">'+esc(this.deviceName(group))+'</span>'+
          '<span class="device-tab-status"><span class="connection-dot is-'+conn.kind+
          '" aria-hidden="true"></span><span class="device-tab-status-text">'+
          esc(conn.label+(conn.detail?" · "+conn.detail:""))+
          '</span></span></span></button>';
      }).join("");
      const tiles=d.metrics.map(m=>'<div class="tile"><div class="label">'+esc(label[m]||m)+'</div><div class="val" data-metric="'+m+'">–</div><div class="unit">'+esc(units[m]||"")+'</div></div>').join("");
      const targets=d.targets.filter(m=>groups[key]?.["target_"+m]).map(m=>'<label class="target">'+esc(label[m])+'<span class="targetrow"><input type="number" inputmode="decimal" data-target="'+m+'"/><button type="button" data-set="'+m+'">Ställ in</button></span></label>').join("");
      const actions=['arm',...(type==='treadmill'?[]:[])].filter(a=>groups[key]?.[a]).map(a=>
        '<button type="button" data-action="'+a+'" '+(a==='stop'?'class="danger"':'')+'>'+({arm:type==="bike"?"Aktivera trainerstyrning":"Aktivera styrning",start:"Start",pause:"Paus",stop:"Stopp"}[a])+'</button>').join("");
      const ftmsTest=type==="treadmill"?(
        '<div class="ftms-test"><div class="ftms-transport">'+
        '<button type="button" data-action="pause" data-ftms-transport>Ⅱ Paus</button>'+
        '<button type="button" class="danger" data-action="stop" data-ftms-transport>■ Stopp</button></div>'+
        '<div class="ftms-step-grid">'+
        '<div class="ftms-step-box"><div class="ftms-step-title">Hastighet</div>'+
        '<div class="ftms-step-values">Steg: 0,5 km/h</div>'+
        '<div class="ftms-step-actions"><button type="button" data-step-kind="speed" data-step-direction="-1" disabled aria-label="Minska hastighet med 0,5 km/h">−</button>'+
        '<span class="ftms-step-display"><span data-step-value="speed">–</span> km/h</span>'+
        '<button type="button" data-step-kind="speed" data-step-direction="1" disabled aria-label="Öka hastighet med 0,5 km/h">+</button></div></div>'+
        '<div class="ftms-step-box"><div class="ftms-step-title">Lutning</div>'+
        '<div class="ftms-step-values">Steg: 1 procentenhet</div>'+
        '<div class="ftms-step-actions"><button type="button" data-step-kind="incline" data-step-direction="-1" disabled aria-label="Minska lutningen med 1 procentenhet">−</button>'+
        '<span class="ftms-step-display"><span data-step-value="incline">–</span> %</span>'+
        '<button type="button" data-step-kind="incline" data-step-direction="1" disabled aria-label="Öka lutningen med 1 procentenhet">+</button></div></div></div>'+
        '<div class="ftms-lock" data-ftms-lock>Starta bandet på löpbandets konsol – styrbehörighet begärs automatiskt.</div>'+
        '<p class="ftms-note">Start och återstart sker endast på löpbandets konsol. När Q5 rapporterar rörelse går det att ändra hastighet och lutning direkt med ±, utan bekräftelser. Stopp är inte ett nödstopp; använd säkerhetsnyckeln vid fara.</p>'+
        '<details class="ftms-advanced"><summary>Avancerat · exakta FTMS-målvärden</summary>'+
        '<div class="controls">'+targets+'</div></details></div>'):"";
      const fanChoices=this.fans();
      const fanOptions=fanChoices.map(([id,s])=>'<option value="'+esc(id)+'"'+(this.fanSelected===id?' selected':'')+'>'+esc(s.attributes?.friendly_name||id)+'</option>').join("");
      const fanPanel=(type==="bike"||type==="headwind")?(
        '<section class="panel" data-fan><h3>💨 Wahoo HEADWIND</h3>'+
        (fanChoices.length?
          '<div class="fan-line"><select data-fan-choice aria-label="Välj fläkt">'+fanOptions+'</select><span class="fan-percent" data-fan-percent>–</span><span class="connection-status"><span class="connection-dot is-unknown" data-fan-dot aria-hidden="true"></span><span data-fan-status>Okänd</span></span></div>'+
          '<div class="controls"><label class="target">Driftläge<select data-fan-mode><option value="off">Av</option><option value="manual">Manuell</option><option value="heart_rate">Puls (sensor i fläkten)</option><option value="speed">Hastighet (sensor i fläkten)</option></select></label>'+
          '<label class="target">Fläkthastighet (%)<span class="targetrow"><input data-fan-target type="number" min="0" max="100" step="5" inputmode="numeric" placeholder="0–100"/><button type="button" data-fan-apply>Ställ in</button></span></label></div>'+
          '<div class="actions"><button data-fan-preset="0" type="button">Av</button><button data-fan-preset="25" type="button">25 %</button><button data-fan-preset="50" type="button">50 %</button><button data-fan-preset="75" type="button">75 %</button><button data-fan-preset="100" type="button">100 %</button></div>'+
          '<p class="fan-note">Pulsstyrning via ditt parkopplade pulsband är huvudläge. HA ändrar inte fläktläget automatiskt. Effektstyrning/adaptiv kylning kräver nyare firmware och konfigureras i Wahoo-appen.</p><p class="fan-note" data-fan-fw>Firmware: okänd</p>'
          :'<p class="fan-note">Lägg till Wahoo HEADWIND som enhet i HomeFitnessCode för gemensam visning och styrning.</p>')+
        '</section>'
      ):"";
      const workoutPanel=["treadmill","bike","rower"].includes(type)?
        '<section class="panel workout" data-workout><div class="workout-content"><div class="workout-note" data-workout-status>Hämtar passinformation…</div>'+
        '<div class="actions"><button type="button" data-workout-save disabled>Avsluta och spara pass</button></div></div></section>':"";
      const historyPanel=["treadmill","bike","rower"].includes(type)?'<section class="panel"><h3>Träningshistorik</h3><div class="workout-history" data-workout-history></div></section>':'<p class="note">Träningshistorik är ännu inte tillgänglig för denna maskin.</p>';
      const settingsPanel=["treadmill","bike","rower"].includes(type)?
        '<section class="panel"><h3>Träningspass och FIT</h3><div class="workout-content">'+
        '<label class="workout-note">FIT-exportprofil <select data-fit-profile><option value="native">HA-ITC Native</option><option value="fenix7pro">Garmin fēnix 7 Pro</option></select></label>'+
        '<label class="workout-note">Paus efter inaktivitet (sekunder) <input data-idle-seconds type="number" min="5" max="300" step="1" value="15"></label>'+
        '<label class="workout-note"><input type="checkbox" data-retain-raw checked> Behåll rådata (JSONL)</label><p class="workout-note">Avmarkera för framtida pass: rådata tas bort först efter verifierad FIT-export. Befintliga filer påverkas inte. Utan JSONL kan passet inte exporteras på nytt med annan profil.</p><div class="workout-note" data-workout-path></div></div></section>':"";
      const capturePanel='<details class="panel capture" data-capture><summary>🔍 Protocol Capture</summary>'+
        '<div class="capture-content"><p class="note">Manuell rådatainspelning för analys (högst 10 minuter, 3 000 paket eller 750 kB). Ingen påverkan på maskinens styrning.</p>'+
        '<div class="capture-detail" data-capture-status role="status" aria-live="polite">Hämtar status…</div>'+
        '<div class="actions"><button type="button" data-capture-action="start">Starta inspelning</button>'+
        '<button type="button" data-capture-action="stop" disabled>Stoppa</button>'+
        '<button type="button" data-capture-action="export" disabled>Exportera JSONL</button></div>'+
        '<p class="capture-detail">Inspelningen hålls tillfälligt i HA-minnet. Exportera innan integrationen startas om. Endast administratörer kan använda funktionen.</p></div></details>';
      const trainPanel=(type==="headwind"||type==="auto")?"":(
        '<section class="stats">'+tiles+'</section><section class="panel"><h3>Styrning</h3>'+
        '<p class="note">Styrbehörighet begärs automatiskt för löpband vid fysisk träning. Övriga maskiner kräver manuell aktivering. Ingen automatisk motorstart.</p>'+
        '<div class="actions">'+actions+'</div>'+
        (type==="treadmill"?ftmsTest:'<div class="controls">'+targets+'</div>')+
        '<div class="message" aria-live="polite"></div></section>'
      );
      this.shadowRoot.innerHTML='<style>'+this.styleText()+'</style><ha-card><div class="root">'+
        '<header class="head"><div><div class="itc-brand"><img src="/homefitnesscode/brand/icon.png" alt=""><span class="kicker">HA-INDOORTRAININGCENTRAL</span></div>'+
        '<strong>'+esc(this.deviceName(groups[key]||{}))+' · '+esc(this._session?.activity||type)+'</strong></div><button data-session-settings>⚙ Inställningar</button></header>'+
        '<div data-machine-content'+(key?'':' hidden')+'>'+
        '<div data-view-panel="training"><p class="note" data-offline-training hidden>Maskinen är frånkopplad.</p><div data-live-training><div class="actions"><button data-display-mode>Träningsdisplay</button><span class="note" data-display-status hidden></span></div><div data-hr-reading aria-live="polite">– bpm</div>'+trainPanel+fanPanel+'</div>'+workoutPanel+'</div>'+
        '<div data-view-panel="history">'+historyPanel+'</div>'+
        '<div data-view-panel="settings"><section class="panel"><h3>♥ Pulskälla</h3><select data-hr-source aria-label="Pulskälla"></select></section>'+settingsPanel+capturePanel+
        '<footer class="foot"><span data-protocol>Protokoll: –</span><span data-arm>Låst</span></footer></div>'+
        '</div></div></ha-card>';
      this.shadowRoot.querySelector('[data-session-settings]')?.addEventListener('click',()=>{this.currentView=this.currentView==="settings"?"training":"settings";void this.exitDisplayMode();this.paintViews();});
      this.shadowRoot.querySelectorAll('[data-view]').forEach(b=>b.addEventListener('click',()=>{this.currentView=b.dataset.view;void this.exitDisplayMode();}));
      this.shadowRoot.querySelector('[data-display-mode]')?.addEventListener('click',()=>{void (this.displayMode?this.exitDisplayMode():this.enterDisplayMode());});
      this.paintViews();
      this.paintDeviceManager();
      this.paintProfiles();
      this.shadowRoot.querySelector('[data-training-profiles]')?.addEventListener('toggle',e=>{this._profilesOpen=e.target.open;if(e.target.open&&!this._profiles)void this.profileAction('list');});
      this.shadowRoot.querySelector('[data-device-manager]')?.addEventListener('toggle',e=>{this._managerOpen=e.target.open;if(e.target.open&&!this._deviceInventory)void this.deviceManagerAction('list');});
      this.shadowRoot.querySelectorAll('[data-device-key]').forEach(button=>button.addEventListener('click',()=>{
        const id=button.dataset.deviceKey;
        if(!groups[id])return;
        this._pendingDevicePreference=null;
        this.chosen=id===this.chosen?null:id;
        this.currentView="training";
        this.signature="";
        this.draw();
        void this.refreshWorkout();
        void this.refreshCapture();
      }));
      this.shadowRoot.querySelector("[data-hr-source]")?.addEventListener("change",e=>{const source=e.target.value;const key=this.chosen;if(this.deviceType(this.collect()[key])==="treadmill"){this.h.callWS({type:"homefitnesscode/workouts",entry_id:key,action:"hr_source",hr_source:source}).then(result=>{(this._workoutStates??={})[key]=result;this.draw();}).catch(err=>{this.message(err?.message||String(err));this.draw();});}else{this.hrSource=source;this.draw();}});
      this.shadowRoot.querySelectorAll('[data-action]').forEach(b=>b.addEventListener('click',()=>this.action(b.dataset.action)));
      this.shadowRoot.querySelectorAll('[data-set]').forEach(b=>b.addEventListener('click',()=>this.setTarget(b.dataset.set)));
      this.shadowRoot.querySelectorAll('[data-step-kind]').forEach(b=>
        b.addEventListener('click',()=>this.incrementTarget(b.dataset.stepKind,Number(b.dataset.stepDirection))));
      this.shadowRoot.querySelector('[data-fan-choice]')?.addEventListener('change',e=>{this.fanSelected=e.target.value;this.signature="";this.draw();});
      this.shadowRoot.querySelector('[data-fan-mode]')?.addEventListener('change',e=>this.fanMode(e.target.value));
      this.shadowRoot.querySelector('[data-fan-apply]')?.addEventListener('click',()=>{
        const input=this.shadowRoot.querySelector('[data-fan-target]');
        if(input.value.trim()!==""&&input.checkValidity())this.fanPercent(Number(input.value));
      });
      this.shadowRoot.querySelectorAll('[data-fan-preset]').forEach(b=>b.addEventListener('click',()=>this.fanPercent(Number(b.dataset.fanPreset))));
      this.shadowRoot.querySelectorAll('[data-capture-action]').forEach(b=>
        b.addEventListener('click',()=>this.captureAction(b.dataset.captureAction)));
      this.shadowRoot.querySelector('[data-workout-save]')?.addEventListener('click',()=>this.saveWorkout());
      this.shadowRoot.querySelector('[data-fit-profile]')?.addEventListener('change',e=>this.updateWorkout("fit_settings",{profile:e.target.value}));
      this.shadowRoot.querySelector('[data-idle-seconds]')?.addEventListener('change',e=>{
        if(e.target.reportValidity()&&e.target.value!=="")this.updateWorkout("fit_settings",{idle_seconds:Number(e.target.value)});
      });
      this.shadowRoot.querySelector('[data-retain-raw]')?.addEventListener('change',e=>{if(!e.target.checked&&!window.confirm('Framtida färdiga pass behåller endast FIT och sammanfattning. Vill du fortsätta?')){e.target.checked=true;return;}this.updateWorkout('fit_settings',{retain_raw:e.target.checked});});
      this.paintCapture();
      this.paintWorkout();
      this.signature=key+':'+type+':'+this.visibleDeviceIds(groups).join(',')+':'+Object.keys(groups[key]||{}).sort().join(',')+':'+this.fans().map(([id])=>id).join(',');
    }
    protocolLabel(d){return d.profile?.startsWith("ant_")||d.protocol==="ant"?"ANT+":d.profile==="tacx_fec"?"BLE · FE-C":"Bluetooth";}
    deviceLine(d){
      const icons={bike:"mdi:bike",rower:"mdi:rowing",treadmill:"mdi:treadmill",heart_rate_monitor:"mdi:heart-pulse",headwind:"mdi:fan"};
      return '<div class="itc-device '+(d.connected?'connected':'disconnected')+'"><ha-icon icon="'+(icons[d.machine]||"mdi:devices")+'"></ha-icon><span><strong>'+esc(d.name)+'</strong><small>'+esc(this.protocolLabel(d))+' · '+(d.disabled?'Inaktiverad':d.connected?'Ansluten':'Frånkopplad')+'</small></span><ha-icon class="itc-link" icon="'+(d.connected?'mdi:check-circle':'mdi:link-off')+'"></ha-icon></div>';
    }
    paintDeviceManager(){
      const host=this.shadowRoot?.querySelector('[data-device-manager-content]');
      if(!host)return;
      const inventory=this._deviceInventory||[];
      const results=this._deviceResults||[];
      const busy=!!this._deviceBusy;
      const errors={ant_busy:"ANT+-mottagaren används. Avsluta passet och inaktivera befintliga ANT+-poster före sökning.",ant_usb_error:"USB-fel. Kontrollera HA-loggen."};
      host.innerHTML='<div class="actions"><button data-dm-scan="all" '+(busy?'disabled':'')+'><ha-icon icon="mdi:magnify"></ha-icon></button><button title="Sök Bluetooth" aria-label="Sök Bluetooth" data-dm-scan="ble" '+(busy?'disabled':'')+'><ha-icon icon="mdi:bluetooth"></ha-icon></button><button title="Sök ANT+" aria-label="Sök ANT+" data-dm-scan="ant" '+(busy?'disabled':'')+'><ha-icon icon="mdi:antenna"></ha-icon></button><button data-dm-refresh '+(busy?'disabled':'')+'>Uppdatera</button></div>'+
        '<p class="note" role="status">'+esc(this._deviceMessage||"Aktivera utrustningen före sökning. Endast administratörer kan lägga till enheter.")+'</p>'+
        '<h3>Registrerade enheter</h3>'+
        (inventory.length?inventory.map(d=>'<div class="panel">'+this.deviceLine(d)+'<div class="actions"><button data-dm-select="'+esc(d.entry_id)+'" '+(busy||d.disabled||!this.visibleDeviceIds(this.collect()).includes(d.entry_id)?'disabled':'')+'>Välj</button><button data-dm-rename="'+esc(d.entry_id)+'" '+(busy?'disabled':'')+'>Byt namn</button><button class="'+(d.disabled?'itc-green':'itc-red')+'" data-dm-enable="'+esc(d.entry_id)+'" '+(busy?'disabled':'')+'>'+(d.disabled?'Aktivera':'Inaktivera')+'</button>'+(["bike","rower","treadmill","auto"].includes(d.machine)?'<button data-dm-limits="'+esc(d.entry_id)+'" '+(busy?'disabled':'')+'>Styrgränser</button>':'')+'</div></div>').join(""):'<p class="note">Inga enheter att visa.</p>')+
        '<h3>Upptäckta enheter</h3>'+
        (results.length?results.map((d,i)=>'<div class="fan-line"><span>'+esc(d.name)+' · '+esc(d.protocol.toUpperCase())+'</span><button data-dm-add="'+i+'" '+(busy?'disabled':'')+'>Lägg till</button></div>').join(""):'<p class="note">Inga nya enheter att visa.</p>')+
        (this._deviceAntError?'<p class="note">'+esc(errors[this._deviceAntError]||this._deviceAntError)+'</p>':'')+
        '<p class="note">Välj sparar önskad maskin och öppnar träningsvyn. Ingen maskin startas. Passprofiler och broadcast är ännu inte aktiverade.</p>';
      host.querySelectorAll('[data-dm-scan]').forEach(b=>b.addEventListener('click',()=>void this.deviceManagerAction('scan',{protocol:b.dataset.dmScan})));
      host.querySelector('[data-dm-refresh]')?.addEventListener('click',()=>void this.deviceManagerAction('list'));
      host.querySelectorAll('[data-dm-select]').forEach(b=>b.addEventListener('click',()=>{
        if(!this.collect()[b.dataset.dmSelect])return;
        void this.deviceManagerAction("select",{entry_id:b.dataset.dmSelect});
      }));
      host.querySelectorAll('[data-dm-rename]').forEach(b=>b.addEventListener('click',()=>{
        const d=inventory.find(x=>x.entry_id===b.dataset.dmRename);if(!d)return;
        const name=window.prompt("Nytt namn",d.name);
        if(name!==null&&name.trim())void this.deviceManagerAction("rename",{entry_id:d.entry_id,name:name.trim()});
      }));
      host.querySelectorAll('[data-dm-enable]').forEach(b=>b.addEventListener('click',()=>{
        const d=inventory.find(x=>x.entry_id===b.dataset.dmEnable);if(!d)return;
        if(!d.disabled&&!window.confirm("Inaktivera "+d.name+"? Historik och registrering behålls."))return;
        void this.deviceManagerAction("enable",{entry_id:d.entry_id,enabled:d.disabled});
      }));
      host.querySelectorAll('[data-dm-limits]').forEach(b=>b.addEventListener('click',()=>{
        const d=inventory.find(x=>x.entry_id===b.dataset.dmLimits);if(!d)return;
        const fields=d.machine==="treadmill"?["speed","incline"]:d.machine==="bike"||d.machine==="rower"?["power","resistance"]:["speed","incline","power","resistance"];
        const limits={};
        const names={speed:"Maxhastighet (km/h)",incline:"Maxlutning (%)",power:"Maxeffekt (W)",resistance:"Maxmotstånd"};
        for(const k of fields){
          const value=window.prompt(names[k],String(d.limits?.[k]??""));
          if(value===null)return;
          if(!value.trim()||!Number.isFinite(Number(value.replace(",",".")))){this._deviceMessage="Ogiltigt gränsvärde.";this.paintDeviceManager();return;}
          limits[k]=Number(value.replace(",","."));
        }
        void this.deviceManagerAction("limits",{entry_id:d.entry_id,limits});
      }));
      host.querySelectorAll('[data-dm-add]').forEach(b=>b.addEventListener('click',()=>{
        const d=results[Number(b.dataset.dmAdd)];if(!d)return;
        const name=window.prompt("Namn på enheten",d.name);
        if(name!==null&&name.trim())void this.deviceManagerAction('add',{key:d.key,name:name.trim()});
      }));
    }
    async deviceManagerAction(action,extra={}){
      if(this._deviceBusy||!this.h?.callWS)return;
      this._deviceBusy=true;
      if(action==="list"&&this._pendingDevicePreference){this.signature="";this.draw();}
        this._deviceMessage=action==="scan"?"Söker efter enheter (ANT+ cirka 12 sekunder)…":"Hämtar enheter…";
      if(action==="scan"){this._deviceResults=[];this._deviceAntError=null;}
      this.paintDeviceManager();
      try{
        const result=await this.h.callWS({type:"homefitnesscode/devices",action,...extra});
        this._deviceInventory=result.registered||[];
        if(Object.prototype.hasOwnProperty.call(result,"selected")){
          this._selectedDevice=result.selected;
          if(action==="list"&&!this._preferenceRestored&&result.selected&& !this.config?.entry_id){this._pendingDevicePreference=result.selected;}
          if(action==="list")this._preferenceRestored=true;
        }
        if(action==="select"){this._pendingDevicePreference=null;this.chosen=result.selected;this.currentView="training";this._managerOpen=false;this.signature="";this.draw();void this.refreshWorkout();void this.refreshCapture();}
        if(action==="scan"){this._deviceResults=result.found||[];this._deviceAntError=result.ant_error;}
        if(action==="add")this._deviceResults=(this._deviceResults||[]).filter(d=>d.key!==result.added);
        this._deviceMessage=action==="scan"?this._deviceResults.length+" nya enheter hittades.":action==="add"?"Enheten har registrerats.":"Enhetslistan uppdaterad.";
      }catch(err){this._deviceMessage=err?.message||String(err);}
      finally{this._deviceBusy=false;this.paintDeviceManager();}
    }
    paintProfiles(){
      const host=this.shadowRoot?.querySelector('[data-profile-content]');if(!host)return;
      const data=this._profiles||{profiles:[],devices:[]},busy=!!this._profileBusy;
      const p=this._profileDraft;
      const devices=data.devices||[];
      const options=(items,value)=>items.map(([id,name])=>'<option value="'+esc(id)+'"'+(id===value?' selected':'')+'>'+esc(name)+'</option>').join("");
      const choices=(kinds)=>devices.filter(d=>!d.disabled&&kinds.includes(d.machine)).map(d=>[d.entry_id,d.name+' · '+d.profile]);
      const field=(key,label,items,value)=>'<label class="target">'+label+'<select data-profile-field="'+key+'">'+options(items,value)+'</select></label>';
      const includeMissing=(items,value)=>value&&!items.some(x=>x[0]===value)?[[value,"Ej tillgänglig – välj ny enhet"],...items]:items;
      let editor="";
      if(p){
        const machine=devices.find(d=>d.entry_id===p.machine);
        const services=p.broadcast?.services||["ftms"];
        editor='<section class="panel"><h3>'+ (p.id?'Redigera profil':'Ny träningsprofil')+'</h3>'+
          '<label class="target">Namn<input data-profile-field="name" maxlength="80" value="'+esc(p.name)+'"></label>'+
          field("machine","Träningsmaskin",includeMissing([["","Välj maskin"],...choices(["bike","rower","treadmill"])],p.machine),p.machine)+
          field("heart_rate","Pulskälla",includeMissing([["auto","Automatiskt"],["none","Ingen"],...choices(["heart_rate_monitor"])],p.heart_rate),p.heart_rate)+
          field("fan","Fläkt",includeMissing([["","Ingen"],...choices(["headwind"])],p.fan),p.fan||"")+
          '<label><input type="checkbox" data-profile-broadcast '+(p.broadcast?.enabled?'checked':'')+'> Förbered FTMS-broadcast</label>'+
          '<p class="note">Sparas som önskemål. Ingen Bluetooth-sändning eller extern styrning startas i denna version.</p>'+
          '<div class="actions"><button data-profile-save '+(busy?'disabled':'')+'>Spara</button><button data-profile-cancel>Avbryt</button></div></section>';
      }
      host.innerHTML='<div class="actions"><button data-profile-new '+(busy?'disabled':'')+'>Ny profil</button><button data-profile-refresh '+(busy?'disabled':'')+'>Uppdatera</button></div>'+
        '<p class="note" role="status">'+esc(this._profileMessage||"Sparade utrustningskombinationer. Profilval är ännu inte ett låst träningspass.")+'</p>'+
        data.profiles.map(x=>'<section class="panel"><strong>'+esc(x.name)+'</strong><p class="note">'+esc(devices.find(d=>d.entry_id===x.machine)?.name||"Maskin saknas")+(data.selected===x.id?' · Vald':'')+(data.default===x.id?' · Standard':'')+'</p><div class="actions">'+
          ['select','edit','duplicate','default','delete'].map((a,i)=>'<button data-profile-action="'+a+'" data-profile-id="'+esc(x.id)+'" '+(busy?'disabled':'')+'>'+['Välj','Redigera','Duplicera','Standard','Ta bort'][i]+'</button>').join("")+'</div></section>').join("")+editor;
      host.querySelector('[data-profile-new]')?.addEventListener('click',()=>{this._profileDraft={name:"",machine:"",heart_rate:"auto",fan:null,broadcast:{enabled:false,services:["ftms"],control:"read_only"}};this.paintProfiles();});
      host.querySelector('[data-profile-refresh]')?.addEventListener('click',()=>void this.profileAction("list"));
      host.querySelectorAll('[data-profile-action]').forEach(b=>b.addEventListener('click',()=>{
        const a=b.dataset.profileAction,id=b.dataset.profileId;
        if(a==="edit"){this._profileDraft=JSON.parse(JSON.stringify(data.profiles.find(x=>x.id===id)));this.paintProfiles();return;}
        if(a==="delete"&&!window.confirm("Ta bort träningsprofilen?"))return;
        void this.profileAction(a,{profile_id:id});
      }));
      host.querySelectorAll('[data-profile-field]').forEach(el=>el.addEventListener('change',()=>{if(this._profileDraft)this._profileDraft[el.dataset.profileField]=el.value||null;}));
      host.querySelector('[data-profile-broadcast]')?.addEventListener('change',e=>{if(this._profileDraft)this._profileDraft.broadcast.enabled=e.target.checked;});
      host.querySelector('[data-profile-cancel]')?.addEventListener('click',()=>{this._profileDraft=null;this.paintProfiles();});
      host.querySelector('[data-profile-save]')?.addEventListener('click',()=>{
        if(!this._profileDraft)return;
        const draft={...this._profileDraft};
        host.querySelectorAll('[data-profile-field]').forEach(el=>{draft[el.dataset.profileField]=el.value||null;});
        void this.profileAction(draft.id?"update":"create",{...(draft.id?{profile_id:draft.id}:{}),profile:draft});
      });
    }
    async profileAction(action,extra={}){
      if(this._profileBusy||!this.h?.callWS)return;
      this._profileBusy=true;this._profileMessage="Hämtar profiler…";this.paintProfiles();
      try{
        this._profiles=await this.h.callWS({type:"homefitnesscode/training_profiles",action,...extra});
        if(action==="create"||action==="update")this._profileDraft=null;
        if(action==="select"){
          const p=this._profiles.profiles.find(x=>x.id===this._profiles.selected);
          if(p&&["discovery","preparation"].includes(this._session?.phase)){
            this._sessionDraft=JSON.parse(JSON.stringify(p));this.signature="";this.draw();
          }else if(p&&this.visibleDeviceIds(this.collect()).includes(p.machine)){
            this.chosen=p.machine;this.currentView="training";this.signature="";this.draw();
            void this.refreshWorkout();void this.refreshCapture();
          }
        }
        this._profileMessage=action==="list"?"Profiler hämtade.":"Profilinställningar sparade.";
      }catch(err){this._profileMessage=err?.message||String(err);}
      finally{this._profileBusy=false;this.paintProfiles();}
    }
    async acquireWakeLock(){
      if(!this.displayMode||this._wakeLock||this._wakeLockPending||!navigator.wakeLock||document.visibilityState!=="visible")return;
      this._wakeLockPending=true;
      try{
        const lock=await navigator.wakeLock.request("screen");
        if(!this.displayMode){await lock.release();return;}
        this._wakeLock=lock;
        lock.addEventListener("release",()=>{if(this._wakeLock===lock)this._wakeLock=null;this.paintViews();});
      }catch(err){this._wakeLock=null;}
      finally{this._wakeLockPending=false;this.paintViews();}
    }
    async releaseWakeLock(){
      const lock=this._wakeLock;this._wakeLock=null;
      if(lock)try{await lock.release();}catch(err){}
    }
    async enterDisplayMode(){
      this.currentView="training";this.displayMode=true;this.paintViews();
      if(this.requestFullscreen&&!document.fullscreenElement){
        try{await this.requestFullscreen();if(this.displayMode)this._enteredFullscreen=true;
          else if(document.fullscreenElement===this)await document.exitFullscreen();}
        catch(err){this._enteredFullscreen=false;}
      }
      if(this.displayMode)void this.acquireWakeLock();
    }
    async exitDisplayMode(){
      this.displayMode=false;this._enteredFullscreen=false;this.paintViews();
      void this.releaseWakeLock();
      if(document.fullscreenElement===this)try{await document.exitFullscreen();}catch(err){}
    }
    paintViews(){
      const view=this.currentView||"training";
      this.shadowRoot.querySelectorAll('[data-view-panel]').forEach(p=>p.hidden=p.dataset.viewPanel!==view);
      this.shadowRoot.querySelectorAll('[data-view]').forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.view===view)));
      this.shadowRoot.querySelector('.root')?.classList.toggle("display-mode",!!this.displayMode);
      const button=this.shadowRoot.querySelector('[data-display-mode]');
      if(button)button.textContent=this.displayMode?"Avsluta träningsdisplay":"Träningsdisplay";
      const settings=this.shadowRoot.querySelector("[data-session-settings]");if(settings)settings.textContent=view==="settings"?"Tillbaka till träning":"⚙ Inställningar";
      const status=this.shadowRoot.querySelector("[data-display-status]");
      if(status){status.hidden=!this.displayMode;status.textContent=this._wakeLock?"Skärmen hålls vaken":"Skärmlås styrs av enheten";}
    }
    async sessionAction(action,extra={}){
      if(this._sessionBusy||!this.h?.callWS)return;
      this._sessionBusy=true;
      this._sessionPending=action;
      if(action!=="status"){this.signature="";this.draw();}
      try{
        const result=await this.h.callWS({type:"homefitnesscode/session",action,...(action==="status"?{}:{revision:this._session?.revision}),...extra});
        const changed=this._session?.revision!==result.revision||this._session?.phase!==result.phase;
        const previous=this._session?.phase;
        this._session=result;
        if(action==="prepare"){this._equipmentEditing=false;this._managerOpen=false;this._profilesOpen=false;}
        if(action==="on"){this._equipmentEditing=true;}
        if(result.phase==="off"&&previous&&previous!=="off"){this._globalHistory=null;this._historyKey=result.selection?.machine||this.chosen;this.currentView="training";void this.exitDisplayMode();}
        if(result.phase==="ready"&&previous!=="ready"){this.currentView="training";this._managerOpen=false;this._profilesOpen=false;this.fanSelected=result.selection?.fan||null;}
        if(action!=="status")this._sessionError="";
        if(changed||action!=="status")this.signature="";
      }catch(err){this._sessionError=err?.message||String(err);}
      finally{this._sessionBusy=false;this._sessionPending=null;if(action!=="status")this.signature="";this.draw();}
    }
    preparationView(){
      const session=this._session,phase=session?.phase||"loading";
      const devices=session?.devices||[];
      const draft=this._sessionDraft??={name:"Träningspass",machine:"",heart_rate:"auto",fan:null,broadcast:{enabled:false,services:["ftms"],control:"read_only"}};
      const choices=(kinds)=>devices.filter(d=>!d.disabled&&kinds.includes(d.machine)).map(d=>[d.entry_id,d.name+" · "+this.protocolLabel(d)+(d.connected?" · ✓ Ansluten":" · Frånkopplad")]);
      const field=(key,label,items,value)=>'<label class="target">'+label+'<select data-session-field="'+key+'">'+items.map(([id,n])=>'<option value="'+esc(id)+'" '+(id===value?'selected':'')+'>'+esc(n)+'</option>').join("")+'</select></label>';
      let content="";
      if(phase==="loading")content='<p class="note">Hämtar ITC-status…</p><button data-session-action="status">Uppdatera</button>';
      else if(phase==="off"){
        content='<p class="note">Aktivera ITC för att förbereda träningspasset.</p><details class="panel" data-off-history'+(this._historyOpen?' open':'')+'><summary>Träningshistorik</summary>'+
          '<div data-global-history></div></details>';
      }
      else if(phase==="discovery"||phase==="preparation"){
        const pending=this._sessionPending==="prepare";
        const editing=phase==="discovery"||this._equipmentEditing||pending;
        const selected=session.selection||{};
        const chosenDevices=devices.filter(d=>[selected.machine,selected.heart_rate,selected.fan,...(selected.auto_hr_entries||[])].includes(d.entry_id));
        content=editing?'<section class="panel"><h3>1 · Utrustning</h3>'+
          field("machine","Träningsmaskin",[["","Välj maskin"],...choices(["bike","rower","treadmill"])],draft.machine)+
          field("heart_rate","Pulskälla",[["auto","Automatiskt"],["none","Ingen"],...choices(["heart_rate_monitor"])],draft.heart_rate)+
          field("fan","Tillbehör",[["","Ingen fläkt"],...choices(["headwind"])],draft.fan||"")+
          '<div class="actions"><button class="itc-green" data-session-action="prepare" '+(pending||!draft.machine?'disabled':'')+'>'+(pending?'Ansluter…':'Anslut vald utrustning')+'</button></div>'+(pending?'<p role="status" class="itc-pending">Ansluter valda enheter…</p>':'')+'</section>'+
          '<details class="panel" data-device-manager'+(this._managerOpen?' open':'')+'><summary>Sök och administrera utrustning</summary><div data-device-manager-content></div></details>'+
          '<details class="panel" data-training-profiles'+(this._profilesOpen?' open':'')+'><summary>Träningsprofiler</summary><div data-profile-content></div></details>':
          '<section class="panel"><div class="head"><h3>Vald utrustning</h3><button data-edit-equipment><ha-icon icon="mdi:pencil"></ha-icon> Ändra</button></div>'+chosenDevices.map(d=>this.deviceLine(d)).join("")+'</section>';
        if(phase==="preparation"&&!editing){
          const selected=session.selection||{};
          const machine=devices.find(d=>d.entry_id===selected.machine);
          const activities=session.activities?.[selected.machine_type]||[];
          const names={walking:"Walking",running:"Running",indoor_cycling:"Indoor Cycling",virtual_cycling:"Virtual Cycling",indoor_rowing:"Indoor Rowing"};
          content+='<section class="panel"><h3>2 · Broadcast</h3><p class="note">Av · Virtual Fitness Bridge är ännu inte tillgänglig.</p></section>'+
            '<section class="panel"><h3>3 · Aktivitet</h3>'+field("activity","Aktivitet",activities.map(a=>[a,names[a]||a]),draft.activity||activities[0])+
            '<p class="note">'+esc(machine?.connected?"Maskinen är ansluten.":"Väntar på vald maskin.")+'</p>'+
            '<button class="itc-green" data-session-action="ready" '+(!session.runtime_available||!machine?.connected||this._sessionBusy&&this._sessionPending!=="status"?'disabled':'')+'><ha-icon icon="mdi:play"></ha-icon> Starta träningspass</button>'+
            (!session.runtime_available?'<p class="note">Aktivitetsstart är spärrad tills inspelning och avslut är inkopplade.</p>':'')+'</section>';
        }
      }else content='<p class="note">'+esc(phase==="save_error"?session.error||"Sparfel":phase)+'</p>'+(phase==="save_error"?'<button data-session-action="retry_save">Försök spara igen</button>':"");
      this.shadowRoot.innerHTML='<style>'+this.styleText()+'</style><ha-card><div class="root"><header class="head"><div><div class="itc-brand"><img src="/homefitnesscode/brand/icon.png" alt=""><span class="kicker">HA-INDOORTRAININGCENTRAL</span></div><strong>'+esc(phase.toUpperCase())+'</strong></div>'+
        (phase==="loading"?'':'<button class="itc-power '+(phase==="off"?'':'itc-green')+'" data-session-action="'+(phase==="off"?'on':'off')+'" '+(["active","paused","finalizing","save_error"].includes(phase)?'disabled':'')+'>'+(phase==="off"?'⏻ På':'⏻ Av')+'</button>')+'</header>'+
        '<p class="note" role="status">'+esc(this._sessionError||"")+'</p>'+content+'</div></ha-card>';
      this.shadowRoot.querySelectorAll('[data-session-field]').forEach(el=>el.addEventListener('change',()=>{
        if(el.dataset.sessionField==="history"){this._historyKey=el.value;this.chosen=el.value||null;this.paintWorkout();void this.refreshWorkout();return;}
        draft[el.dataset.sessionField]=el.value||null;
        const connect=this.shadowRoot.querySelector('[data-session-action="prepare"]');if(connect)connect.disabled=!draft.machine||this._sessionPending==="prepare";
      }));
      this.shadowRoot.querySelector('[data-edit-equipment]')?.addEventListener('click',()=>{this._equipmentEditing=true;this.signature="";this.draw();});
      this.shadowRoot.querySelector('[data-off-history]')?.addEventListener('toggle',e=>{this._historyOpen=e.target.open;if(e.target.open){this.paintGlobalHistory();void this.refreshGlobalHistory();}});
      if(phase==="off"&&this._historyOpen){this.paintGlobalHistory();if(!this._globalHistory&&!this._historyLoading)void this.refreshGlobalHistory();}
      this.shadowRoot.querySelectorAll('[data-session-action]').forEach(el=>el.addEventListener('click',()=>{
        const action=el.dataset.sessionAction;
        if(action==="prepare")void this.sessionAction(action,{profile:{...draft,broadcast:{enabled:false,services:["ftms"],control:"read_only"}}});
        else if(action==="ready")void this.sessionAction(action,{activity:this.shadowRoot.querySelector('[data-session-field="activity"]')?.value});
        else void this.sessionAction(action);
      }));
      this.paintDeviceManager();this.paintProfiles();
      this.shadowRoot.querySelector('[data-device-manager]')?.addEventListener('toggle',e=>{this._managerOpen=e.target.open;if(e.target.open)void this.deviceManagerAction("list");});
      this.shadowRoot.querySelector('[data-training-profiles]')?.addEventListener('toggle',e=>{this._profilesOpen=e.target.open;if(e.target.open)void this.profileAction("list");});
    }
    draw(){
      if(!this.h)return;
      if(!this.shadowRoot)this.attachShadow({mode:"open"});
      if(!this._session||!["ready","active","paused"].includes(this._session.phase)||!this._session.runtime_available){
        const stamp="session:"+JSON.stringify(this._session)+":"+String(this._sessionError||"");
        if(this.signature!==stamp){this.signature=stamp;this.preparationView();}return;
      }
      this.chosen=this._session.selection?.machine||null;
      const groups=this.collect(),ids=this.visibleDeviceIds(groups);
      if(this._pendingDevicePreference&&ids.includes(this._pendingDevicePreference)){if(!this.chosen)this.chosen=this._pendingDevicePreference;this._pendingDevicePreference=null;}
      if(!ids.length){this.shadowRoot.innerHTML='<ha-card><div style="padding:22px">Inga maskiner registrerade. Konfigurera HA-IndoorTrainingCentral först.</div></ha-card>';this.signature="";return;}
      const key=ids.includes(this.chosen)?this.chosen:null;this.chosen=key;
      const g=groups[key]||{};
      const type=key?this.deviceType(g):"auto";
      if(this.signature!==key+':'+type+':'+ids.join(',')+':'+Object.keys(g).sort().join(',')+':'+this.fans().map(([id])=>id).join(','))this.shell(key,type,groups);
      const connection=this.connectionStatus(g);
      const connected=connection.kind==="connected",armed=this.value(g,"armed")==="on";
      for(const button of this.shadowRoot.querySelectorAll('[data-device-key]')){
        const group=groups[button.dataset.deviceKey];
        if(!group)continue;
        const status=this.connectionStatus(group);
        button.classList.toggle("is-selected",button.dataset.deviceKey===key);
        button.classList.toggle("is-connected",status.kind==="connected");
        button.setAttribute("aria-pressed",button.dataset.deviceKey===key?"true":"false");
        button.setAttribute("aria-label", (defs[this.deviceType(group)]?.name||defs.auto.name)+
          ": "+this.deviceName(group)+", "+status.label+
          (status.detail?", "+status.detail:""));
        button.querySelector(".connection-dot").className="connection-dot is-"+status.kind;
        button.querySelector(".device-tab-icon")?.classList.toggle("is-moving",this.moving(group));
        button.querySelector(".device-tab-status-text").textContent=
          status.label+(status.detail?" · "+status.detail:"");
      }
      if(!key)return;
      const training=this.shadowRoot.querySelector('[data-live-training]');
      if(training)training.hidden=!connected;
      const offline=this.shadowRoot.querySelector('[data-offline-training]');
      if(offline)offline.hidden=connected;
      this.shadowRoot.querySelector('[data-machine-runner]')?.classList.toggle("is-moving",this.moving(g));
      this.shadowRoot.querySelector('[data-protocol]').textContent="Protokoll: "+(this.value(g,"protocol")||"–");
      this.shadowRoot.querySelector('[data-arm]').textContent=type==="headwind"?"Fläktstyrning separat":(armed?"Styrning aktiverad":"Styrning låst");
      const hrSelect=this.shadowRoot.querySelector("[data-hr-source]");
      const hrBands=Object.entries(groups).filter(([,v])=>this.deviceType(v)==="heart_rate_monitor");
      if(hrSelect){
        const options='<option value="__auto__">Automatiskt</option><option value="">Träningsmaskinen</option>'+hrBands.map(([id,v])=>'<option value="'+esc(id)+'">'+esc(this.deviceName(v))+'</option>').join("");
        if(hrSelect._options!==options){hrSelect.innerHTML=options;hrSelect._options=options;}
        const workout=this._workoutStates?.[key];
        hrSelect.disabled=type==="treadmill"&&!!workout?.active;
        hrSelect.value=type==="treadmill"?(workout?.hr_preference??"__auto__"):(this.hrSource??"__auto__");
        const selected=type==="treadmill"?workout?.hr_source_id:(hrSelect.value==="__auto__"?hrBands.find(([,v])=>this.value(v,"connected")==="on"&&Number(this.value(v,"heart_rate_bpm"))>0)?.[0]:hrSelect.value);
        const source=selected?groups[selected]:g;
        const pulse=source&&this.value(source,"connected")==="on"?this.display(source,"heart_rate_bpm"):"–";
        const battery=source&&this.value(source,"connected")==="on"?this.display(source,"battery_percent"):"–";
        this.shadowRoot.querySelector("[data-hr-reading]").textContent=pulse+" bpm · "+(selected?(workout?.hr_source_name||this.deviceName(source||{})):"Träningsmaskinen")+(selected?" · Batteri "+battery+(battery==="–"?"":" %"):"");
        this.shadowRoot.querySelectorAll('[data-metric="heart_rate_bpm"]').forEach(el=>el.textContent=pulse);
      }
      this.shadowRoot.querySelectorAll('[data-metric]:not([data-metric="heart_rate_bpm"])').forEach(el=>el.textContent=this.display(g,el.dataset.metric));
      this.shadowRoot.querySelectorAll('[data-action]').forEach(b=>{
        const e=g[b.dataset.action];
        b.disabled=!connected||!e||e.state==="unavailable"||
          (b.dataset.action!=="arm"&&!armed);
      });
      this.shadowRoot.querySelectorAll('[data-step-value]').forEach(el=>
        el.textContent=this.display(g,el.dataset.stepValue==="speed"?"speed_kmh":"incline_percent"));
      const lock=this.shadowRoot.querySelector('[data-ftms-lock]');
      if(lock)lock.textContent=!connected?"Bluetooth frånkopplat – inga FTMS-kommandon möjliga.":
        !armed?"Styrning låst – starta bandet fysiskt. Vid nekad behörighet kan du försöka igen manuellt.":
        this.moving(g)?"Bandet rör sig – hastighet och lutning kan ändras med ±.":
        "Starta bandet först på konsolen – ± aktiveras när Q5 rapporterar rörelse.";
      this.shadowRoot.querySelectorAll('[data-step-kind]').forEach(button=>{
        const cmd=this.quickTarget(g,button.dataset.stepKind,Number(button.dataset.stepDirection));
        button.disabled=!cmd||!!this._stepBusy;
        button.title=cmd?"Målvärde: "+cmd.value+(button.dataset.stepKind==="speed"?" km/h":" %"):
          "Starta bandet först. Styrning måste vara aktiv och värdet inom FTMS-gränserna.";
      });
      this.refreshFan(type);
      this.paintCapture();
      this.paintWorkout();
      this.shadowRoot.querySelectorAll('[data-target]').forEach(input=>{
        const e=g["target_"+input.dataset.target];
        input.disabled=!connected||!armed||
          (type==="treadmill"&&!this.moving(g))||
          !e||e.state==="unavailable";
        if(e){
          for(const k of ["min","max","step"])if(e.attributes[k]!==undefined)input[k]=e.attributes[k];
          if(this.shadowRoot.activeElement!==input&&e.state!=="unavailable")input.placeholder=e.state;
        }
        this.shadowRoot.querySelector('[data-set="'+input.dataset.target+'"]').disabled=input.disabled;
      });
    }
    refreshFan(type){
      if(type!=="bike"&&type!=="headwind")return;
      const item=this.fanEntity(), fan=item?.[1], mode=this.modeEntity(fan);
      const e=this.shadowRoot.querySelector('[data-fan-percent]');
      if(!e)return;
      const available=!!fan&&!invalid(fan.state);
      const reported=fan?.attributes?.percentage;
      const pct=(reported===undefined||reported===null)?NaN:Number(reported);
      const value=Number.isFinite(pct)?pct:null;
      e.textContent=value!==null&&available?value+" %":"–";
      const status=this.shadowRoot.querySelector('[data-fan-status]');
      const fanConnected=available&&this.value(this.collect()[fan?.attributes?.hfc_key]||{},"connected")==="on";
      status.textContent=fanConnected?"Ansluten":(available?"Status okänd":"Frånkopplad");
      this.shadowRoot.querySelector('[data-fan-dot]').className=
        "connection-dot is-"+(fanConnected?"connected":available?"unknown":"disconnected");
      const fwNode=this.shadowRoot.querySelector('[data-fan-fw]');
      if(fwNode){
        const key=fan.attributes?.hfc_key;
        const fw=Object.values(this.h.states).find(s=>s.attributes?.hfc_key===key&&s.attributes?.hfc_metric==="firmware_version");
        fwNode.textContent="Firmware: "+(fw&&!invalid(fw.state)?fw.state:"ej avläst");
      }
      const sel=this.shadowRoot.querySelector('[data-fan-mode]');
      sel.disabled=!available||!mode||invalid(mode[1].state);
      if(mode&&!invalid(mode[1].state))sel.value=mode[1].state;
      const speed=this.shadowRoot.querySelector('[data-fan-target]');
      speed.disabled=!available;
      speed.placeholder=value!==null&&available?String(value):"0–100";
      this.shadowRoot.querySelector('[data-fan-apply]').disabled=!available;
      this.shadowRoot.querySelectorAll('[data-fan-preset]').forEach(btn=>btn.disabled=!available);
    }
    async refreshGlobalHistory(){
      if(this._historyLoading||!this.h?.callWS)return;
      this._historyLoading=true;this.paintGlobalHistory();
      try{
        const result=await this.h.callWS({type:"homefitnesscode/history",action:"list"});
        this._globalHistory=result.sessions||[];this._historyError="";
      }catch(err){this._historyError=err?.message||String(err);}
      finally{this._historyLoading=false;this.paintGlobalHistory();}
    }
    paintGlobalHistory(){
      const host=this.shadowRoot?.querySelector("[data-global-history]");if(!host)return;
      const rows=this._globalHistory||[];
      const icons={bike:"mdi:bike",rower:"mdi:rowing",treadmill:"mdi:treadmill"};
      const names={bike:"Cykling",rower:"Rodd",treadmill:"Löpband"};
      const filter=this._historyFilter||"all";
      const visible=rows.filter(x=>filter==="all"||(x.machine_type||"treadmill")===filter);
      host.innerHTML='<div class="actions"><select aria-label="Filtrera historik" data-history-filter>'+[["all","Alla aktiviteter"],["treadmill","Löpband"],["bike","Cykling"],["rower","Rodd"]].map(([id,name])=>'<option value="'+id+'" '+(id===filter?'selected':'')+'>'+name+'</option>').join("")+'</select><button title="Uppdatera historik" aria-label="Uppdatera historik" data-history-refresh><ha-icon icon="mdi:refresh"></ha-icon></button></div>'+
        (this._historyError?'<p role="alert">'+esc(this._historyError)+'</p>':"")+
        (this._historyLoading&&!rows.length?'<p>Hämtar historik…</p>':visible.length?visible.map(x=>{
          const i=rows.indexOf(x),kind=x.machine_type||"treadmill",date=x.started_at?new Date(x.started_at).toLocaleString("sv-SE"):"Okänt datum";
          const seconds=Math.max(0,Math.round(Number(x.elapsed_s)||0));
          const duration=[Math.floor(seconds/3600),Math.floor(seconds/60)%60,seconds%60].map(n=>String(n).padStart(2,"0")).join(":");
          return '<div class="itc-history-row"><ha-icon icon="'+(icons[kind]||"mdi:run")+'"></ha-icon><div><strong>'+esc(x.session_name||names[kind]||"Träningspass")+'</strong><small>'+esc(date)+' · '+esc(names[kind]||kind)+' · '+esc(x.device_name||"")+'</small><small>'+duration+' · '+esc(x.distance_km||0)+' km · '+esc(x.energy_kcal||0)+' kcal</small><details><summary>Detaljer</summary><p class="note">'+(x.complete?'Sparat':'Ofullständigt pass')+(x.average_heart_rate_bpm?' · Puls '+esc(x.average_heart_rate_bpm)+' bpm':'')+'</p><div class="actions">'+(x.complete?'<button data-history-fit="'+i+'">Hämta FIT</button>':'')+'<button data-history-rename="'+i+'">Byt namn</button></div></details></div></div>';
        }).join(""):'<p class="note">Inga sparade pass.</p>');
      host.querySelector("[data-history-filter]").onchange=e=>{this._historyFilter=e.target.value;this.paintGlobalHistory();};
      host.querySelector("[data-history-refresh]").onclick=()=>void this.refreshGlobalHistory();
      host.querySelectorAll("[data-history-fit]").forEach(b=>b.onclick=()=>void this.archiveAction("fit_download",rows[Number(b.dataset.historyFit)]));
      host.querySelectorAll("[data-history-rename]").forEach(b=>b.onclick=()=>{const row=rows[Number(b.dataset.historyRename)],name=prompt("Passnamn",row.session_name||"");if(name!==null)void this.archiveAction("rename",row,name);});
    }
    async archiveAction(action,row,name){
      if(this._archiveBusy||!row)return;
      this._archiveBusy=true;
      try{
        const result=await this.h.callWS({type:"homefitnesscode/history",action,entry_id:row.entry_id,session_id:row.id,...(name===undefined?{}:{name})});
        if(action==="fit_download"){
          const bytes=Uint8Array.from(atob(result.base64),c=>c.charCodeAt(0));
          const url=URL.createObjectURL(new Blob([bytes],{type:"application/octet-stream"}));
          const a=document.createElement("a");a.href=url;a.download=result.filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
        }else await this.refreshGlobalHistory();
      }catch(err){this._historyError=err?.message||String(err);this.paintGlobalHistory();}
      finally{this._archiveBusy=false;}
    }
    paintWorkout(){
      const node=this.shadowRoot?.querySelector('[data-workout-status]');
      if(!node)return;
      const s=this._workoutStates?.[this.chosen];
      const err=this._workoutErrors?.[this.chosen];
      const busy=this._workoutBusy===this.chosen;
      if(err)node.textContent="Fel vid passhämtning: "+err;
      else if(!s)node.textContent="Hämtar passinformation…";
      else if(s.paused)node.textContent="⏸ Pausat · återupptas vid fysisk aktivitet";
      else if(s.active)node.textContent="● Spelar in · "+s.elapsed_s+
        " s · "+(s.current_met!=null?Number(s.current_met).toFixed(1)+" MET · ":"")+Number(s.distance_km||0).toLocaleString("sv-SE",{maximumFractionDigits:3})+
        " km · cirka "+Math.ceil((s.raw_bytes||0)/1024)+" kB rådata";
      else if(s.saving)node.textContent="Sparar pass och läser tillbaka rådata…";
      else node.textContent=this._session?.phase==="off"?"Välj träningsmaskin för att visa sparade pass.":"Redo. Inspelning startar automatiskt vid fysisk aktivitet.";
      let dialog=this.shadowRoot.querySelector('[data-pause-dialog]');
      if(s?.pause_pending&&!dialog){
        dialog=document.createElement("dialog");
        dialog.dataset.pauseDialog="";
        dialog.innerHTML='<h3>Träningspass pausat</h3><p>Ingen aktivitet har registrerats på '+esc(s.idle_seconds||15)+' sekunder. Vill du fortsätta senare?</p><div class="actions"><button data-keep>Behåll pausat</button><button data-finish>Avsluta och spara</button></div>';
        node.parentNode.append(dialog);
        dialog.addEventListener("cancel",e=>e.preventDefault());
        dialog.querySelector("[data-keep]").onclick=()=>this.updateWorkout("keep_paused",{});
        dialog.querySelector("[data-finish]").onclick=()=>this.updateWorkout("save",{});
        dialog.showModal();
      }else if(!s?.pause_pending&&dialog){dialog.close();dialog.remove();}
      const btn=this.shadowRoot.querySelector('[data-workout-save]');
      if(btn)btn.disabled=busy||!s?.active;
      const profile=this.shadowRoot.querySelector('[data-fit-profile]');
      if(profile){profile.value=s?.fit_profile||"native";profile.disabled=busy||!s;}
      const idle=this.shadowRoot.querySelector('[data-idle-seconds]');
      if(idle){if(this.shadowRoot.activeElement!==idle)idle.value=s?.idle_seconds||15;idle.disabled=busy||!s||!!s.active;}
      const retention=this.shadowRoot.querySelector('[data-retain-raw]');
      if(retention){retention.checked=s?.retain_raw!==false;retention.disabled=busy||!s||!!s.active||!!s.saving;}
      const history=this.shadowRoot.querySelector('[data-workout-history]');
      if(history){
        const sessions=s?.recent||[];
        history.innerHTML=sessions.length?sessions.slice(0,5).map(x=>{
          const date=x.started_at?new Date(x.started_at).toLocaleString("sv-SE"):"Okänt datum";
          const seconds=Math.max(0,Math.round(Number(x.elapsed_s)||0));
          const duration=[Math.floor(seconds/3600),Math.floor((seconds%3600)/60),
            seconds%60].map(n=>String(n).padStart(2,"0")).join(":");
          const distance=Number(x.distance_km||0).toLocaleString("sv-SE",
            {minimumFractionDigits:2,maximumFractionDigits:3});
          return '<div class="workout-row"><strong>'+esc(x.session_name||"Löpband")+' · '+esc(date)+
            (x.complete?' · Sparat':' · Återställt efter avbrott')+'</strong>'+
            esc(duration)+' · '+esc(distance)+' km · '+esc(x.energy_kcal||0)+
            ' kcal · '+(x.heart_rate_samples?'Puls '+esc(x.average_heart_rate_bpm)+' / max '+esc(x.max_heart_rate_bpm)+' bpm · ':'')+esc(x.raw_frames||0)+' datapaket'+(x.average_met!=null?' · MET '+esc(x.average_met)+' / max '+esc(x.max_met)+' · '+esc(x.met_minutes)+' MET-min':'')+(x.complete?'<div class="actions"><button type="button" data-fit-id="'+esc(x.id)+'">Hämta FIT</button><button type="button" data-rename-id="'+esc(x.id)+'">Byt namn</button></div>':'')+'</div>';
        }).join(""):'<div class="workout-note">Inga sparade pass ännu.</div>';
        history.querySelectorAll('[data-fit-id]').forEach(b=>b.addEventListener('click',()=>this.downloadFit(b.dataset.fitId)));
        history.querySelectorAll('[data-rename-id]').forEach(b=>b.addEventListener('click',()=>{
          const id=b.dataset.renameId;
          const name=prompt("Passnamn",sessions.find(x=>x.id===id)?.session_name||"Löpband");
          if(name!==null)this.updateWorkout("rename",{session_id:id,name});
        }));
      }
      const path=this.shadowRoot.querySelector('[data-workout-path]');
      if(path)path.textContent=s?.storage_directory?
        'Lagring på HA: '+s.storage_directory+' (FIT + rådata .jsonl + .summary.json)':'';
    }
    async updateWorkout(action,extra){
      const key=this.chosen;
      if(!key||this._workoutBusy)return;
      this._workoutBusy=key;
      try{
        const result=await this.h.callWS({type:"homefitnesscode/workouts",entry_id:key,action,...extra});
        (this._workoutStates??={})[key]=result;
        if(this._workoutErrors)delete this._workoutErrors[key];
      }catch(err){
        (this._workoutErrors??={})[key]=err?.message||String(err);
      }finally{
        this._workoutBusy=null;
        if(this.chosen===key)this.draw();
      }
    }
    async downloadFit(id){
      const key=this.chosen;
      if(!key||this._workoutBusy)return;
      const state=this._workoutStates?.[key];
      const session=state?.recent?.find(x=>x.id===id);
      const profile=session?.raw_available===false?(session.fit_profile||"native"):(state?.fit_profile||"native");
      this._workoutBusy=key;
      try{
        const result=await this.h.callWS({type:"homefitnesscode/workouts",entry_id:key,
          action:"fit_download",session_id:id,profile});
        const bytes=Uint8Array.from(atob(result.base64),c=>c.charCodeAt(0));
        const url=URL.createObjectURL(new Blob([bytes],{type:"application/octet-stream"}));
        const a=document.createElement("a");
        a.href=url;a.download=result.filename;a.click();
        setTimeout(()=>URL.revokeObjectURL(url),1000);
      }catch(err){
        (this._workoutErrors??={})[key]=err?.message||String(err);
      }finally{
        this._workoutBusy=null;
        if(this.chosen===key)this.paintWorkout();
      }
    }
    async refreshWorkout(){
      if(!this.h?.callWS||!this.chosen||this._workoutBusy||this._workoutPolling)return;
      const key=this.chosen;
      this._workoutPolling=true;
      try{
        const result=await this.h.callWS({type:"homefitnesscode/workouts",
          entry_id:key,action:"status"});
        (this._workoutStates??={})[key]=result;
        if(this._workoutErrors)delete this._workoutErrors[key];
      }catch(err){
        (this._workoutErrors??={})[key]=err?.message||String(err);
      }finally{
        this._workoutPolling=false;
        if(this.chosen===key)this.paintWorkout();
      }
    }
    async saveWorkout(){
      const key=this.chosen;
      if(!this.h?.callWS||!key||this._workoutBusy||!this._workoutStates?.[key]?.active)return;
      if(!confirm("Avsluta inspelningen och spara passet? ITC stängs av efter lyckad sparning. Fysisk utrustning stoppas inte automatiskt."))return;
      this._workoutBusy=key;
      this.paintWorkout();
      try{
        const result=await this.h.callWS({type:"homefitnesscode/workouts",
          entry_id:key,action:"save"});
        (this._workoutStates??={})[key]=result;
        if(this._workoutErrors)delete this._workoutErrors[key];
      }catch(err){
        (this._workoutErrors??={})[key]=err?.message||String(err);
      }finally{
        this._workoutBusy=null;
        if(this.chosen===key)this.paintWorkout();
      }
    }
    paintCapture(){
      if(!this.shadowRoot)return;
      const statusNode=this.shadowRoot.querySelector('[data-capture-status]');
      if(!statusNode)return;
      const s=this._captureStates?.[this.chosen];
      const error=this._captureErrors?.[this.chosen];
      const busy=this._captureBusy===this.chosen;
      if(error)statusNode.textContent="Fel: "+error;
      else if(!s)statusNode.textContent="Hämtar status…";
      else if(s.active)statusNode.textContent="● Spelar in · "+s.count+
        " paket · "+Math.ceil(s.bytes/1024)+" kB · upp till "+s.seconds_remaining+" s kvar";
      else if(s.started_at)statusNode.textContent="Stoppad ("+
        ({manual:"manuellt",timeout:"tidsgräns",record_limit:"paketgräns",
          byte_limit:"storleksgräns",unload:"avslutad"}[s.stop_reason]||"klar")+
        ") · "+s.count+" paket · "+Math.ceil(s.bytes/1024)+" kB";
      else statusNode.textContent="Ingen inspelning startad";
      for(const action of ["start","stop","export"]){
        const btn=this.shadowRoot.querySelector('[data-capture-action="'+action+'"]');
        if(btn)btn.disabled=busy||(action==="start"?!!s?.active:
          action==="stop"?!s?.active:!s?.count);
      }
    }
    async refreshCapture(){
      if(!this.h?.callWS||!this.chosen||this._captureBusy||this._capturePolling)return;
      const key=this.chosen;
      this._capturePolling=true;
      try{
        const result=await this.h.callWS({type:"homefitnesscode/protocol_capture",
          entry_id:key,action:"status"});
        (this._captureStates??={})[key]=result;
        if(this._captureErrors)delete this._captureErrors[key];
      }catch(err){
        (this._captureErrors??={})[key]=err?.message||String(err);
      }finally{
        this._capturePolling=false;
        if(this.chosen===key)this.paintCapture();
      }
    }
    async captureAction(action){
      const key=this.chosen;
      if(!this.h?.callWS||!key||this._captureBusy)return;
      const prev=this._captureStates?.[key];
      if(action==="start"&&prev?.count&&!prev.active&&
        !confirm("En ny inspelning ersätter den tidigare. Fortsätta?"))return;
      this._captureBusy=key;
      this.paintCapture();
      try{
        const result=await this.h.callWS({type:"homefitnesscode/protocol_capture",
          entry_id:key,action});
        (this._captureStates??={})[key]=result.status||result;
        if(this._captureErrors)delete this._captureErrors[key];
        if(action==="export"){
          if(!result.jsonl)throw new Error("Det finns ingen inspelning att exportera.");
          const blob=new Blob([result.jsonl],{type:"application/x-ndjson;charset=utf-8"});
          const url=URL.createObjectURL(blob),a=document.createElement("a");
          a.href=url;
          a.download="itc-protocol-"+new Date().toISOString().replace(/[:.]/g,"-")+".jsonl";
          document.body.appendChild(a);a.click();a.remove();
          setTimeout(()=>URL.revokeObjectURL(url),1000);
        }
      }catch(err){
        (this._captureErrors??={})[key]=err?.message||String(err);
      }finally{
        this._captureBusy=null;
        if(this.chosen===key)this.paintCapture();
      }
    }
    async fanMode(mode){
      const item=this.fanEntity(), selector=this.modeEntity(item?.[1]);
      if(!selector||invalid(selector[1].state))return;
      await this.call("select","select_option",{entity_id:selector[0],option:mode});
    }
    async fanPercent(percent){
      const item=this.fanEntity(), fan=item?.[1];
      if(!item||invalid(fan.state)||!Number.isInteger(percent)||percent<0||percent>100)return;
      if(percent===0)await this.call("fan","turn_off",{entity_id:item[0]});
      else await this.call("fan","set_percentage",{entity_id:item[0],percentage:percent});
    }
    async action(name){
      const g=this.collect()[this.chosen],entry=g?.[name];
      if(!entry||entry.state==="unavailable")return;
      if(name==="start")return;
      await this.call("button","press",{entity_id:entry.id});
    }
    async incrementTarget(kind,direction){
      if(this._stepBusy||!this.h?.callService)return;
      const key=this.chosen;
      const group=this.collect()[key];
      const command=this.quickTarget(group,kind,direction);
      if(!command){this.message("Ingen giltig FTMS-ändring möjlig just nu.");return;}
      // Only a connected, armed and moving treadmill allows +/- targets.
      // No repeated confirmation dialogs once movement is confirmed.
      this._stepBusy=true;
      this.draw();
      try{
        await this.h.callService("number","set_value",{
          entity_id:command.entity_id,value:command.value});
        this.message("FTMS-målvärde skickat: "+command.value.toLocaleString("sv-SE")+
          (kind==="speed"?" km/h":" %")+". Kontrollera faktiskt värde på maskinen.");
      }catch(err){
        this.message("FTMS-kommandot misslyckades: "+(err?.message||err));
      }finally{
        this._stepBusy=false;
        if(this.chosen===key)this.draw();
      }
    }
    async setTarget(kind){
      const g=this.collect()[this.chosen],entry=g?.["target_"+kind],el=this.shadowRoot.querySelector('[data-target="'+kind+'"]');
      if(!entry||entry.state==="unavailable"||!el||el.value.trim()==="")return;
      if(this.deviceType(g)==="treadmill"&&!this.moving(g)){
        this.message("Starta löpbandet först innan du ändrar FTMS-målvärden.");
        return;
      }
      const v=Number(el.value);
      if(!Number.isFinite(v)||!el.checkValidity()){this.message("Otillåtet värde.");return;}
      // Exact target entry is behind the collapsed Advanced panel and shares
      // the same armed/moving limits; it does not prompt on every adjustment.
      await this.call("number","set_value",{entity_id:entry.id,value:v});
      el.value="";
    }
    async call(domain,service,data){
      try{await this.h.callService(domain,service,data);this.message("Kommando kvitterat av Home Assistant – kontrollera maskinens faktiska värde.");}
      catch(err){this.message("Kommandot misslyckades: "+(err?.message||err));}
    }
    message(v){const e=this.shadowRoot.querySelector(".message")||
      this.shadowRoot.querySelector("[data-fan-status]");if(e)e.textContent=v;}
  }
  if(!customElements.get("indoor-training-central-card"))customElements.define("indoor-training-central-card",Card);
  // Existing dashboards retain the legacy card type.
  if(!customElements.get("homefitnesscode-card"))customElements.define("homefitnesscode-card",class LegacyIndoorTrainingCard extends Card {});
  window.customCards=window.customCards||[];
  if(!window.customCards.some(card=>card.type==="indoor-training-central-card")){
    window.customCards.push({type:"indoor-training-central-card",name:"HA-IndoorTrainingCentral",description:"Inomhusträning: löpband, cykel, rodd och HEADWIND"});
  }
})();
