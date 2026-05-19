import React, { useState, useEffect } from 'react';
import { 
  UploadCloud, 
  CheckCircle, 
  AlertCircle, 
  ScanLine, 
  FastForward, 
  Film, 
  Lock, 
  Activity, 
  Brain, 
  User, 
  Sparkles, 
  MessageSquare, 
  Check, 
  X, 
  AlertTriangle,
  HelpCircle,
  RefreshCw,
  FileText
} from 'lucide-react';
import { 
  analyzeDeepfakeVideo, 
  getDeepfakeStatus, 
  getPOIs, 
  factCheckVideo, 
  getMediaStatus, 
  getClaims,
  type POI
} from '../services/api';
import { cn } from '../utils/cn';

export function VideoAnalyzer() {
  const [activeTab, setActiveTab] = useState<'deepfake' | 'factcheck'>('deepfake');

  // Shared variables
  const [pois, setPois] = useState<POI[]>([]);
  const [selectedPoi, setSelectedPoi] = useState<string>('');

  // Custom Separate Scan states
  const [contextType, setContextType] = useState<'poi' | 'separate'>('poi');
  const [customContext, setCustomContext] = useState<string>('');
  const [separatePoiId, setSeparatePoiId] = useState<number | null>(null);

  // Tab 1: Deepfake states
  const [dfFile, setDfFile] = useState<File | null>(null);
  const [dfMediaId, setDfMediaId] = useState<number | null>(null);
  const [dfStatus, setDfStatus] = useState<'idle' | 'uploading' | 'processing' | 'completed' | 'error'>('idle');
  const [dfConfidence, setDfConfidence] = useState<number | null>(null);
  const [dfDragActive, setDfDragActive] = useState(false);

  // Tab 2: Fact-check states
  const [fcFile, setFcFile] = useState<File | null>(null);
  const [fcMediaId, setFcMediaId] = useState<number | null>(null);
  const [fcStatus, setFcStatus] = useState<'idle' | 'uploading' | 'processing' | 'completed' | 'error'>('idle');
  const [fcDragActive, setFcDragActive] = useState(false);
  const [transcript, setTranscript] = useState<string>('');
  const [extractedClaims, setExtractedClaims] = useState<any[]>([]);

  // Fetch Monitored POIs on mount
  useEffect(() => {
    const loadPois = async () => {
      try {
        const data = await getPOIs();
        // Filter out "Separate Scan" POI from monitored dropdown lists
        const filtered = data.filter(p => p.name !== 'Separate Scan');
        setPois(filtered);
        
        const sepPoi = data.find(p => p.name === 'Separate Scan');
        if (sepPoi) {
          setSeparatePoiId(sepPoi.id);
        }

        if (filtered.length > 0) {
          setSelectedPoi(filtered[0].id.toString());
        }
      } catch (e) {
        console.error("Failed to load POIs:", e);
      }
    };
    loadPois();
  }, []);

  // Polling for Deepfake status
  useEffect(() => {
    let interval: ReturnType<typeof setInterval>;
    if (dfStatus === 'processing' && dfMediaId) {
      interval = setInterval(async () => {
        try {
          const res = await getDeepfakeStatus(dfMediaId);
          const mediaData = res.data || res;
          
          if (mediaData.deepfake_status === 'completed') {
            setDfConfidence(mediaData.deepfake_confidence);
            setDfStatus('completed');
          } else if (mediaData.deepfake_status === 'error') {
            setDfStatus('error');
          }
        } catch (error) {
          console.error("Deepfake polling error:", error);
        }
      }, 3000);
    }
    return () => {
      if (interval) clearInterval(interval);
    };
  }, [dfStatus, dfMediaId]);

  // Polling for Fact-Check Vocal status
  useEffect(() => {
    let interval: ReturnType<typeof setInterval>;
    if (fcStatus === 'processing' && fcMediaId) {
      interval = setInterval(async () => {
        try {
          const media = await getMediaStatus(fcMediaId);
          if (media.transcription_status === 'completed') {
            setTranscript(media.transcription_text || '');
            
            // Retrieve all verified claims associated with this Subject/Scan to render
            let activePoiId = Number(selectedPoi);
            if (contextType === 'separate') {
              let targetPoiId = separatePoiId;
              if (!targetPoiId) {
                const latestPois = await getPOIs();
                const found = latestPois.find(p => p.name === 'Separate Scan');
                if (found) {
                  targetPoiId = found.id;
                  setSeparatePoiId(found.id);
                }
              }
              activePoiId = targetPoiId || 0;
            }

            if (activePoiId) {
              const claims = await getClaims(activePoiId);
              // Render claims relevant to this POI session
              setExtractedClaims(claims);
            }
            setFcStatus('completed');
          } else if (media.transcription_status.startsWith('error')) {
            setFcStatus('error');
          }
        } catch (error) {
          console.error("Vocal fact-check polling error:", error);
        }
      }, 4500);
    }
    return () => {
      if (interval) clearInterval(interval);
    };
  }, [fcStatus, fcMediaId, selectedPoi, contextType, separatePoiId]);

  // Deepfake upload helpers
  const handleDfDrag = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.type === "dragenter" || e.type === "dragover") {
      setDfDragActive(true);
    } else if (e.type === "dragleave") {
      setDfDragActive(false);
    }
  };

  const handleDfDrop = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setDfDragActive(false);
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      setDfFile(e.dataTransfer.files[0]);
    }
  };

  const handleDfChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    e.preventDefault();
    if (e.target.files && e.target.files[0]) {
      setDfFile(e.target.files[0]);
    }
  };

  const handleDfAnalyze = async () => {
    if (!dfFile) return;
    setDfStatus('uploading');
    try {
      const res = await analyzeDeepfakeVideo(dfFile);
      setDfMediaId(res.id);
      setDfStatus('processing');
    } catch (error) {
      console.error(error);
      setDfStatus('error');
    }
  };

  // Vocal Fact-check upload helpers
  const handleFcDrag = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.type === "dragenter" || e.type === "dragover") {
      setFcDragActive(true);
    } else if (e.type === "dragleave") {
      setFcDragActive(false);
    }
  };

  const handleFcDrop = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setFcDragActive(false);
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      setFcFile(e.dataTransfer.files[0]);
    }
  };

  const handleFcChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    e.preventDefault();
    if (e.target.files && e.target.files[0]) {
      setFcFile(e.target.files[0]);
    }
  };

  const handleFcAnalyze = async () => {
    if (!fcFile) return;
    if (contextType === 'poi' && !selectedPoi) return;
    setFcStatus('uploading');
    try {
      const poiIdToSend = contextType === 'poi' ? Number(selectedPoi) : 0;
      const res = await factCheckVideo(fcFile, poiIdToSend, contextType === 'separate' ? customContext : undefined);
      setFcMediaId(res.id);
      setFcStatus('processing');
    } catch (error) {
      console.error(error);
      setFcStatus('error');
    }
  };

  const circumference = 2 * Math.PI * 45;
  const strokeDashoffset = dfConfidence !== null ? circumference - (dfConfidence / 100) * circumference : circumference;

  return (
    <div className="space-y-8 pb-12">
      <div className="bg-[#020617] rounded-3xl p-6 sm:p-8 border border-slate-800/60 shadow-2xl relative overflow-hidden">
        {/* Glow Effects */}
        <div className="absolute top-[-50%] right-[-10%] w-[60%] h-[150%] bg-indigo-500/10 rotate-12 blur-[100px] pointer-events-none" />
        <div className="absolute bottom-[-50%] left-[-10%] w-[40%] h-[150%] bg-blue-500/10 rotate-12 blur-[100px] pointer-events-none" />

        <div className="relative z-10 space-y-6">
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 border-b border-slate-800/50 pb-6">
            <div>
              <h1 className="text-3xl font-black text-white tracking-tight uppercase border-l-4 border-indigo-500 pl-4 py-1">AI Video Ingestion Console</h1>
              <p className="mt-2 text-slate-400 font-medium pl-5 max-w-2xl text-sm">
                Advanced media verification pipeline. Perform deepfake authenticity analysis or trigger automated speech fact-checking audits.
              </p>
            </div>

            {/* Premium Tab Bar */}
            <div className="flex border border-slate-800 p-1 bg-slate-900/50 rounded-2xl max-w-xs shrink-0 self-start sm:self-center">
              <button
                onClick={() => setActiveTab('deepfake')}
                className={cn(
                  "py-2 px-4 rounded-xl font-black uppercase tracking-widest text-[10px] transition-all duration-300 flex items-center gap-1.5",
                  activeTab === 'deepfake'
                    ? "bg-indigo-600 text-white shadow-lg shadow-indigo-600/20"
                    : "text-slate-400 hover:text-slate-200"
                )}
              >
                <Film className="h-3.5 w-3.5" />
                Authenticity
              </button>
              <button
                onClick={() => setActiveTab('factcheck')}
                className={cn(
                  "py-2 px-4 rounded-xl font-black uppercase tracking-widest text-[10px] transition-all duration-300 flex items-center gap-1.5",
                  activeTab === 'factcheck'
                    ? "bg-indigo-600 text-white shadow-lg shadow-indigo-600/20"
                    : "text-slate-400 hover:text-slate-200"
                )}
              >
                <Brain className="h-3.5 w-3.5" />
                Vocal Audit
              </button>
            </div>
          </div>

          {activeTab === 'deepfake' ? (
            /* ==================== TAB 1: DEEPFAKE ANALYZER ==================== */
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-8 mt-6">
              {/* Upload Area */}
              <div className={cn(
                "flex flex-col items-center justify-center border-2 border-dashed rounded-2xl p-12 transition-all duration-300 relative bg-slate-900/40 backdrop-blur-sm min-h-[400px]",
                dfDragActive ? "border-indigo-500 bg-indigo-500/10 shadow-[0_0_30px_rgba(99,102,241,0.2)]" : "border-slate-800 hover:border-indigo-500/50 hover:bg-slate-800/40",
                (dfStatus === 'uploading' || dfStatus === 'processing') && "opacity-50 pointer-events-none"
              )}
                onDragEnter={handleDfDrag}
                onDragLeave={handleDfDrag}
                onDragOver={handleDfDrag}
                onDrop={handleDfDrop}
              >
                <input
                  type="file"
                  className="absolute inset-0 w-full h-full opacity-0 cursor-pointer"
                  accept="video/*,image/*"
                  onChange={handleDfChange}
                  disabled={dfStatus === 'uploading' || dfStatus === 'processing'}
                />
                
                <div className="h-20 w-20 rounded-full bg-slate-800/80 flex items-center justify-center mb-6 shadow-xl border border-slate-700/50 group-hover:scale-110 transition-transform">
                  <UploadCloud className="h-10 w-10 text-indigo-400" />
                </div>

                {dfFile ? (
                  <div className="text-center space-y-2">
                    <p className="text-lg font-bold text-white flex items-center justify-center gap-2">
                      <Film className="h-5 w-5 text-indigo-400" />
                      {dfFile.name}
                    </p>
                    <p className="text-sm text-slate-400 font-medium">
                      {(dfFile.size / (1024 * 1024)).toFixed(2)} MB • Ready for authenticity scan
                    </p>
                  </div>
                ) : (
                  <div className="text-center">
                    <p className="text-lg font-bold text-white">Drag & drop compromised media here</p>
                    <p className="text-sm text-slate-400 font-medium mt-2">or click to browse secure local files</p>
                  </div>
                )}

                {dfFile && dfStatus === 'idle' && (
                  <button
                    onClick={(e) => { e.stopPropagation(); handleDfAnalyze(); }}
                    className="mt-8 relative overflow-hidden rounded-xl bg-indigo-600 px-8 py-3 font-bold text-white uppercase tracking-widest shadow-[0_0_20px_rgba(99,102,241,0.4)] hover:shadow-[0_0_30px_rgba(99,102,241,0.6)] transition-all flex items-center gap-3 z-20 group"
                  >
                     <ScanLine className="h-5 w-5 group-hover:rotate-180 transition-transform duration-700" /> 
                     Initiate Scan
                     <div className="absolute inset-0 bg-gradient-to-r from-transparent via-white/20 to-transparent -translate-x-full group-hover:translate-x-full transition-transform duration-1000 ease-in-out" />
                  </button>
                )}
              </div>

              {/* Analysis Results / Status Area */}
              <div className="flex flex-col items-center justify-center p-8 bg-slate-900/50 rounded-2xl border border-slate-800/60 shadow-xl relative min-h-[400px]">
                
                {dfStatus === 'idle' && (
                  <div className="text-center opacity-40">
                    <Lock className="h-16 w-16 mx-auto text-slate-500 mb-4" />
                    <p className="text-sm font-bold uppercase tracking-widest text-slate-400">Awaiting Signal</p>
                  </div>
                )}

                {(dfStatus === 'uploading' || dfStatus === 'processing') && (
                  <div className="text-center px-4">
                    <div className="relative h-40 w-40 mx-auto mb-8">
                       <div className="absolute inset-0 rounded-full border-4 border-indigo-500/20 shadow-[0_0_30px_rgba(99,102,241,0.3)]" />
                       <div className="absolute inset-0 rounded-full border-4 border-indigo-500 border-t-transparent animate-spin" />
                       <div className="absolute inset-4 rounded-full border-4 border-blue-500/20" />
                       <div className="absolute inset-4 rounded-full border-4 border-blue-500 border-t-transparent animate-spin direction-reverse" style={{ animationDirection: 'reverse' }} />
                       <div className="absolute inset-0 flex items-center justify-center">
                          <Activity className="h-10 w-10 text-indigo-400 animate-pulse" />
                       </div>
                    </div>
                    <h3 className="text-xl font-black text-white uppercase tracking-widest animate-pulse">
                      {dfStatus === 'uploading' ? 'Uplinking Media' : 'Analyzing Signatures'}
                    </h3>
                    <p className="text-sm text-slate-400 font-bold mt-3 max-w-xs mx-auto">
                      Scanning for generative artifacts, anomalous frame blending, and facial topology distortions utilizing Reality Defender verification APIs.
                    </p>
                  </div>
                )}

                {dfStatus === 'error' && (
                  <div className="text-center">
                    <div className="h-24 w-24 rounded-full bg-red-500/20 flex items-center justify-center mx-auto mb-6 shadow-[0_0_30px_rgba(239,68,68,0.3)] border border-red-500/30">
                      <AlertCircle className="h-12 w-12 text-red-500" />
                    </div>
                    <h3 className="text-xl font-black text-white uppercase tracking-widest text-red-400">Analysis Failed</h3>
                    <p className="text-slate-400 font-medium mt-2 text-sm max-w-xs mx-auto">
                      The intelligence pipeline encountered an error processing this request. Please try again or verify Reality Defender settings.
                    </p>
                    <button 
                      onClick={() => { setDfStatus('idle'); setDfFile(null); setDfConfidence(null); }}
                      className="mt-6 text-sm font-bold text-indigo-400 hover:text-indigo-300 tracking-wider uppercase"
                    >
                      RESET MODULE
                    </button>
                  </div>
                )}

                {dfStatus === 'completed' && dfConfidence !== null && (
                  <div className="text-center w-full animate-in fade-in zoom-in duration-500">
                    <div className="relative h-56 w-56 mx-auto mb-8 flex items-center justify-center">
                      <svg className="transform -rotate-90 w-full h-full" viewBox="0 0 100 100">
                        <circle
                          className="text-slate-800 stroke-current"
                          strokeWidth="8"
                          cx="50"
                          cy="50"
                          r="45"
                          fill="transparent"
                        ></circle>
                        <circle
                          className={cn(
                            "stroke-current transition-all duration-1500 ease-out",
                            dfConfidence > 80 ? "text-red-500" : dfConfidence > 50 ? "text-amber-500" : "text-emerald-500"
                          )}
                          strokeWidth="8"
                          strokeLinecap="round"
                          cx="50"
                          cy="50"
                          r="45"
                          fill="transparent"
                          strokeDasharray={circumference}
                          strokeDashoffset={strokeDashoffset}
                        ></circle>
                      </svg>
                      <div className="absolute flex flex-col items-center justify-center">
                        <span className={cn(
                          "text-5xl font-black tracking-tighter drop-shadow-lg",
                          dfConfidence > 80 ? "text-white" : dfConfidence > 50 ? "text-white" : "text-white"
                        )}>
                          {dfConfidence.toFixed(1)}%
                        </span>
                        <span className="text-[10px] font-bold text-slate-400 uppercase tracking-[0.2em] mt-1">Deepfake Confidence</span>
                      </div>
                    </div>

                    <div className="bg-slate-900/80 p-4 rounded-xl border border-slate-700/50 inline-block w-full max-w-sm">
                       <p className="text-sm font-bold text-white uppercase tracking-wider mb-2 border-b border-slate-700/50 pb-2">Verdict</p>
                       {dfConfidence > 80 ? (
                         <p className="text-red-400 font-bold text-sm">Critical Alert. High probability of generative manipulation detected. This media is severely compromised.</p>
                       ) : dfConfidence > 50 ? (
                         <p className="text-amber-400 font-bold text-sm">Warning. Proceed with caution. Intermediate probability of manipulation or heavy editing.</p>
                       ) : (
                         <p className="text-emerald-400 font-bold text-sm">Clear. Negligible signs of generative manipulation. Authentic media probable.</p>
                       )}
                    </div>
                    
                    <div className="mt-8">
                       <button 
                          onClick={() => { setDfStatus('idle'); setDfFile(null); setDfConfidence(null); }}
                          className="text-xs font-black text-indigo-400 hover:text-indigo-300 tracking-[0.1em] uppercase flex items-center justify-center gap-2 mx-auto"
                        >
                          <FastForward className="h-4 w-4" /> Process Next Target
                        </button>
                    </div>
                  </div>
                )}
              </div>
            </div>
          ) : (
            /* ==================== TAB 2: AI VOCAL FACT-CHECKER ==================== */
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-8 mt-6 items-stretch">
              
              {/* Left Settings & Upload Deck (5 Columns) */}
              <div className="lg:col-span-5 flex flex-col space-y-6">
                
                {/* Speaker Selector Card */}
                <div className="card-premium relative overflow-hidden bg-[#020617] border-slate-800 text-white p-6 flex-shrink-0">
                  <div className="absolute top-[-10%] right-[-10%] w-[40%] h-[40%] bg-indigo-500/10 blur-[50px] pointer-events-none" />
                  
                  <h3 className="text-xs font-black uppercase tracking-widest text-slate-400 mb-4 flex items-center gap-2 relative z-10">
                    <User className="h-4 w-4 text-indigo-400 animate-pulse" />
                    Speaker Identity & Context
                  </h3>

                  {/* Context Type Toggle Selector */}
                  <div className="flex border border-slate-850 p-1 bg-slate-950/80 rounded-xl mb-4 relative z-10">
                    <button
                      type="button"
                      onClick={() => setContextType('poi')}
                      className={cn(
                        "flex-1 py-1.5 rounded-lg font-black uppercase tracking-widest text-[9px] transition-all duration-300",
                        contextType === 'poi'
                          ? "bg-indigo-600 text-white shadow-md shadow-indigo-600/10"
                          : "text-slate-400 hover:text-slate-200"
                      )}
                    >
                      Link Monitored Subject
                    </button>
                    <button
                      type="button"
                      onClick={() => setContextType('separate')}
                      className={cn(
                        "flex-1 py-1.5 rounded-lg font-black uppercase tracking-widest text-[9px] transition-all duration-300",
                        contextType === 'separate'
                          ? "bg-indigo-600 text-white shadow-md shadow-indigo-600/10"
                          : "text-slate-400 hover:text-slate-200"
                      )}
                    >
                      Separate Scan
                    </button>
                  </div>

                  <div className="space-y-4 relative z-10">
                    {contextType === 'poi' ? (
                      <>
                        <div>
                          <label htmlFor="poi-select" className="block text-[10px] font-black uppercase tracking-widest text-slate-500 mb-2">
                            Monitored Subject (POI)
                          </label>
                          <select
                            id="poi-select"
                            value={selectedPoi}
                            onChange={(e) => setSelectedPoi(e.target.value)}
                            disabled={fcStatus === 'uploading' || fcStatus === 'processing'}
                            className="w-full rounded-xl bg-slate-900 border border-slate-800 text-slate-200 py-3 px-4 text-xs font-black uppercase tracking-wider focus:outline-none focus:border-indigo-500/80 transition-colors disabled:opacity-40"
                          >
                            {pois.map((poi) => (
                              <option key={poi.id} value={poi.id}>
                                {poi.name}
                              </option>
                            ))}
                          </select>
                        </div>
                        
                        {selectedPoi && pois.length > 0 && (
                          <div className="p-3.5 rounded-xl bg-slate-900/60 border border-slate-850 text-[10px] font-medium text-slate-400 leading-relaxed">
                            <span className="font-bold text-indigo-400 uppercase tracking-widest block mb-1">Active Context Resolution Profile:</span>
                            {pois.find(p => p.id.toString() === selectedPoi)?.description || "Context initialized."}
                          </div>
                        )}
                      </>
                    ) : (
                      <>
                        <div>
                          <label htmlFor="custom-context" className="block text-[10px] font-black uppercase tracking-widest text-slate-500 mb-2">
                            Custom Scan Context / Topic (Optional)
                          </label>
                          <textarea
                            id="custom-context"
                            rows={2}
                            value={customContext}
                            onChange={(e) => setCustomContext(e.target.value)}
                            disabled={fcStatus === 'uploading' || fcStatus === 'processing'}
                            placeholder="e.g. Political speech addressing green energy transition and carbon taxing..."
                            className="w-full rounded-xl bg-slate-900 border border-slate-800 text-slate-200 py-2.5 px-4 text-xs font-medium placeholder:text-slate-600 focus:outline-none focus:border-indigo-500/80 transition-colors disabled:opacity-40 resize-none"
                          />
                        </div>

                        <div className="p-3.5 rounded-xl bg-slate-900/60 border border-slate-850 text-[10px] font-medium text-slate-400 leading-relaxed">
                          <span className="font-bold text-indigo-400 uppercase tracking-widest block mb-1">Separate Scan Profile:</span>
                          Audio speech will be processed as its own standalone event. OSINT fact-checks will be resolved directly from the web and optional custom context.
                        </div>
                      </>
                    )}
                  </div>
                </div>

                {/* Upload Card */}
                <div className={cn(
                  "flex-1 flex flex-col items-center justify-center border-2 border-dashed rounded-2xl p-8 transition-all duration-300 relative bg-slate-900/40 backdrop-blur-sm",
                  fcDragActive ? "border-indigo-500 bg-indigo-500/10 shadow-[0_0_30px_rgba(99,102,241,0.2)]" : "border-slate-800 hover:border-indigo-500/50 hover:bg-slate-800/40",
                  (fcStatus === 'uploading' || fcStatus === 'processing') && "opacity-50 pointer-events-none"
                )}
                  onDragEnter={handleFcDrag}
                  onDragLeave={handleFcDrag}
                  onDragOver={handleFcDrag}
                  onDrop={handleFcDrop}
                >
                  <input
                    type="file"
                    className="absolute inset-0 w-full h-full opacity-0 cursor-pointer"
                    accept="video/*,audio/*"
                    onChange={handleFcChange}
                    disabled={fcStatus === 'uploading' || fcStatus === 'processing'}
                  />

                  <div className="h-16 w-16 rounded-full bg-slate-800/80 flex items-center justify-center mb-5 border border-slate-700/50">
                    <UploadCloud className="h-8 w-8 text-indigo-400" />
                  </div>

                  {fcFile ? (
                    <div className="text-center space-y-2">
                      <p className="text-base font-bold text-white flex items-center justify-center gap-1.5">
                        <Film className="h-4 w-4 text-indigo-400" />
                        {fcFile.name}
                      </p>
                      <p className="text-xs text-slate-400 font-medium">
                        {(fcFile.size / (1024 * 1024)).toFixed(2)} MB • Ready for extraction
                      </p>
                    </div>
                  ) : (
                    <div className="text-center">
                      <p className="text-sm font-bold text-white">Drag & drop vocal speech video or audio</p>
                      <p className="text-xs text-slate-400 font-medium mt-1">or click to browse secure files</p>
                    </div>
                  )}

                  {fcFile && fcStatus === 'idle' && (
                    <button
                      onClick={(e) => { e.stopPropagation(); handleFcAnalyze(); }}
                      className="mt-6 relative overflow-hidden rounded-xl bg-indigo-600 px-6 py-2.5 text-xs font-bold text-white uppercase tracking-widest shadow-lg shadow-indigo-600/20 hover:bg-indigo-500 transition-all flex items-center gap-2 group z-20"
                    >
                       <Brain className="h-4 w-4" /> 
                       Start Fact-Check
                    </button>
                  )}
                </div>

              </div>

              {/* Right Output Log Feed (7 Columns) */}
              <div className="lg:col-span-7">
                <div className="flex flex-col p-6 sm:p-8 bg-slate-900/50 rounded-3xl border border-slate-800/60 shadow-xl relative min-h-[500px]">
                  
                  {fcStatus === 'idle' && (
                    <div className="flex-1 flex flex-col items-center justify-center text-center opacity-40 py-12">
                      <Lock className="h-14 w-14 mx-auto text-slate-500 mb-4" />
                      <p className="text-xs font-black uppercase tracking-widest text-slate-400">Awaiting Signal</p>
                      <p className="text-[10px] text-slate-500 font-medium mt-2 max-w-xs leading-relaxed">
                        Assign speaker context profile and upload video file to initiate factual cross-reference checks.
                      </p>
                    </div>
                  )}

                  {(fcStatus === 'uploading' || fcStatus === 'processing') && (
                    <div className="flex-1 flex flex-col items-center justify-center text-center px-4 py-12">
                      <div className="relative h-32 w-32 mx-auto mb-6">
                         <div className="absolute inset-0 rounded-full border-4 border-indigo-500/20 shadow-[0_0_20px_rgba(99,102,241,0.2)]" />
                         <div className="absolute inset-0 rounded-full border-4 border-t-indigo-500 animate-spin" />
                         <Brain className="h-10 w-10 text-indigo-400 absolute inset-0 m-auto animate-pulse" />
                      </div>
                      <h3 className="text-base font-black text-white uppercase tracking-widest animate-pulse">
                        {fcStatus === 'uploading' ? 'Uplinking Media Segment' : 'Extracting & Auditing Speech'}
                      </h3>
                      <p className="text-xs text-slate-400 font-bold mt-2.5 max-w-sm mx-auto leading-relaxed">
                        Converting codec, transcribing speech using neural pipelines, isolating factual assertions, and cross-referencing live web repositories.
                      </p>
                    </div>
                  )}

                  {fcStatus === 'error' && (
                    <div className="flex-1 flex flex-col items-center justify-center text-center py-12">
                      <div className="h-20 w-20 rounded-full bg-red-500/20 flex items-center justify-center mx-auto mb-6 border border-red-500/30">
                        <AlertCircle className="h-10 w-10 text-red-500" />
                      </div>
                      <h3 className="text-lg font-black text-white uppercase tracking-widest text-red-400">Pipeline Failed</h3>
                      <p className="text-slate-400 font-medium mt-2 text-xs max-w-xs mx-auto leading-relaxed">
                        The vocal processing pipeline encountered a codec or API error. Verify your video contains valid audio streams and try again.
                      </p>
                      <button 
                        onClick={() => { setFcStatus('idle'); setFcFile(null); setTranscript(''); setExtractedClaims([]); }}
                        className="mt-6 text-xs font-bold text-indigo-400 hover:text-indigo-300 tracking-wider uppercase"
                      >
                        RESET MODULE
                      </button>
                    </div>
                  )}

                  {fcStatus === 'completed' && (
                    <div className="space-y-6 animate-in fade-in duration-500">
                      
                      {/* Transcript accordion section */}
                      <div className="p-4 rounded-2xl bg-slate-950/60 border border-slate-850">
                        <h4 className="text-[10px] font-black uppercase tracking-widest text-slate-400 flex items-center gap-1.5 mb-2">
                          <FileText className="h-3.5 w-3.5 text-indigo-400" />
                          Extracted Audio Transcription
                        </h4>
                        <p className="text-xs font-medium text-slate-300 leading-relaxed max-h-36 overflow-y-auto pr-2 scrollbar-custom">
                          "{transcript || "No audible statements extracted."}"
                        </p>
                      </div>

                      {/* Extracted Claim list */}
                      <div className="space-y-4">
                        <h4 className="text-[10px] font-black uppercase tracking-widest text-slate-400 flex items-center gap-1.5 border-b border-slate-800 pb-2">
                          <Sparkles className="h-3.5 w-3.5 text-indigo-400" />
                          Audited Claims Feed
                        </h4>

                        {extractedClaims.length === 0 ? (
                          <p className="text-xs font-medium text-slate-500 italic">
                            Speech processed successfully, but no direct factual claims could be isolated.
                          </p>
                        ) : (
                          <div className="space-y-4 max-h-[300px] overflow-y-auto pr-2 scrollbar-custom">
                            {extractedClaims.map((claim, index) => {
                              const isFalse = claim.status === 'unfulfilled';
                              const isTrue = claim.status === 'fulfilled';
                              const isPartial = claim.status === 'partial';

                              return (
                                <div key={claim.id || index} className="p-4 rounded-2xl bg-slate-900 border border-slate-800/80 hover:border-slate-700/60 transition-all space-y-3 relative overflow-hidden group">
                                  {/* Right side color banner */}
                                  <div className={cn(
                                    "absolute top-0 bottom-0 right-0 w-1",
                                    isFalse ? "bg-rose-500/80" : isTrue ? "bg-emerald-500/80" : isPartial ? "bg-amber-500/80" : "bg-indigo-500/80"
                                  )} />
                                  
                                  <div className="flex items-start justify-between gap-3">
                                    <div className="space-y-1">
                                      <span className={cn(
                                        "inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[9px] font-black uppercase tracking-wider",
                                        isFalse ? "bg-rose-500/10 text-rose-400" : isTrue ? "bg-emerald-500/10 text-emerald-400" : isPartial ? "bg-amber-500/10 text-amber-400" : "bg-indigo-500/10 text-indigo-400"
                                      )}>
                                        {isFalse && <X className="h-2.5 w-2.5" />}
                                        {isTrue && <Check className="h-2.5 w-2.5" />}
                                        {isPartial && <AlertTriangle className="h-2.5 w-2.5" />}
                                        {claim.status}
                                      </span>
                                      <p className="text-xs font-black text-white leading-relaxed pr-8">
                                        {claim.description}
                                      </p>
                                    </div>
                                    <span className="text-[10px] font-black text-slate-500 whitespace-nowrap bg-slate-950 px-2 py-1 rounded-lg">
                                      {(claim.confidence * 100).toFixed(0)}% Match
                                    </span>
                                  </div>

                                  <p className="text-[10px] text-slate-400 font-medium leading-relaxed bg-slate-950/40 p-2.5 rounded-xl border border-slate-850">
                                    <span className="font-bold text-indigo-400 uppercase tracking-widest block mb-0.5">AI Fact-Check Insight:</span>
                                    {claim.ai_insight}
                                  </p>
                                </div>
                              );
                            })}
                          </div>
                        )}
                      </div>

                      {/* Footer Actions */}
                      <div className="flex items-center justify-between border-t border-slate-800 pt-4 mt-6">
                        <span className="text-[9px] font-black uppercase tracking-widest text-slate-500">
                          {extractedClaims.length} Claims Isolated • OSINT Audited
                        </span>
                        <button 
                          onClick={() => { setFcStatus('idle'); setFcFile(null); setTranscript(''); setExtractedClaims([]); }}
                          className="text-[10px] font-black text-indigo-400 hover:text-indigo-300 tracking-[0.1em] uppercase flex items-center gap-1.5"
                        >
                          <RefreshCw className="h-3 w-3" /> Reset Pipeline
                        </button>
                      </div>

                    </div>
                  )}

                </div>
              </div>

            </div>
          )}
        </div>
      </div>
    </div>
  );
}
