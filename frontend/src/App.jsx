import React, { useState, useEffect } from 'react';
import './App.css';

// Helper component to display a copyable value with an inline copy icon
const CopyableValue = ({ value, style }) => {
  const [copiedValue, setCopiedValue] = useState(false);

  if (!value || value === '—') {
    return <span className="data-value" style={style}>—</span>;
  }

  const handleCopy = (e) => {
    e.stopPropagation();
    navigator.clipboard.writeText(value);
    setCopiedValue(true);
    setTimeout(() => setCopiedValue(false), 1500);
  };

  return (
    <span className="data-value" style={{ display: 'inline-flex', alignItems: 'center', justifyContent: (style && style.textAlign === 'right') ? 'flex-end' : 'flex-start', gap: '6px', ...style }}>
      {value}
      <button
        type="button"
        onClick={handleCopy}
        style={{
          background: 'transparent',
          border: 'none',
          color: copiedValue ? 'var(--color-emerald)' : 'var(--text-muted)',
          cursor: 'pointer',
          padding: '2px',
          display: 'inline-flex',
          alignItems: 'center',
          justifyContent: 'center',
          transition: 'color 0.2s',
        }}
        title="Copy to clipboard"
      >
        {copiedValue ? (
          <svg width="12" height="12" fill="none" stroke="currentColor" strokeWidth="2" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
          </svg>
        ) : (
          <svg width="12" height="12" fill="none" stroke="currentColor" strokeWidth="2" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" d="M8 5H6a2 2 0 00-2 2v12a2 2 0 002 2h10a2 2 0 002-2v-1M8 5a2 2 0 002 2h2a2 2 0 002-2M8 5a2 2 0 002 2h2a2 2 0 002-2M8 5a2 2 0 012-2h2a2 2 0 012 2m0 0h2a2 2 0 012 2v3m2 4H10m0 0l3-3m-3 3l3 3" />
          </svg>
        )}
      </button>
    </span>
  );
};

const API_BASE = import.meta.env.VITE_API_URL || 
  (typeof window !== 'undefined' && window.location.port === '5173' 
    ? 'http://127.0.0.1:8000/api' 
    : '/api');

// Helper to parse a single line of CSV correctly, taking care of quoted text containing commas
const parseCSVLine = (text) => {
  const result = [];
  let current = '';
  let inQuotes = false;
  
  for (let i = 0; i < text.length; i++) {
    const char = text[i];
    if (char === '"') {
      inQuotes = !inQuotes;
    } else if (char === ',' && !inQuotes) {
      result.push(current.trim());
      current = '';
    } else {
      current += char;
    }
  }
  result.push(current.trim());
  return result;
};

function App() {
  const [file, setFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState(null);
  const [isPdf, setIsPdf] = useState(false);
  const [format, setFormat] = useState('json');
  const [model, setModel] = useState('qwen2.5vl:7b');
  const [models, setModels] = useState(['qwen2.5vl:7b']);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [csvContent, setCsvContent] = useState(null);
  const [activeTab, setActiveTab] = useState('visual');
  const [copied, setCopied] = useState(false);
  const [dragOver, setDragOver] = useState(false);

  // Fetch available models from backend on mount
  useEffect(() => {
    fetch(`${API_BASE}/models`, {
      headers: {
        'ngrok-skip-browser-warning': 'true'
      }
    })
      .then((res) => res.json())
      .then((data) => {
        if (data.models && data.models.length > 0) {
          setModels(data.models);
          // Set active model to default if present, else first available
          const firstModelName = typeof data.models[0] === 'object' ? data.models[0].name : data.models[0];
          const hasQwen = data.models.some(m => {
            const name = typeof m === 'object' ? m.name : m;
            return name === 'qwen2.5vl:7b';
          });
          if (hasQwen) {
            setModel('qwen2.5vl:7b');
          } else {
            setModel(firstModelName);
          }
        }
      })
      .catch((err) => console.warn('Failed to load models from server, using fallback.', err));
  }, []);

  // Cleanup object URL on file change
  useEffect(() => {
    return () => {
      if (previewUrl) {
        URL.revokeObjectURL(previewUrl);
      }
    };
  }, [previewUrl]);

  const handleFileChange = (e) => {
    const selectedFile = e.target.files[0];
    processFile(selectedFile);
  };

  const processFile = (selectedFile) => {
    if (!selectedFile) return;
    setFile(selectedFile);
    setResult(null);
    setCsvContent(null);
    
    const ext = selectedFile.name.split('.').pop().toLowerCase();
    if (ext === 'pdf') {
      setIsPdf(true);
      setPreviewUrl(null);
    } else {
      setIsPdf(false);
      setPreviewUrl(URL.createObjectURL(selectedFile));
    }
  };

  const handleDragOver = (e) => {
    e.preventDefault();
    setDragOver(true);
  };

  const handleDragLeave = () => {
    setDragOver(false);
  };

  const handleDrop = (e) => {
    e.preventDefault();
    setDragOver(false);
    const droppedFile = e.dataTransfer.files[0];
    processFile(droppedFile);
  };

  const handleRemoveFile = (e) => {
    e.stopPropagation();
    setFile(null);
    setPreviewUrl(null);
    setIsPdf(false);
    setResult(null);
    setCsvContent(null);
  };

  const handleProcessSubmit = async () => {
    if (!file) return;
    setLoading(true);
    setResult(null);
    setCsvContent(null);
    setActiveTab('visual');

    const formData = new FormData();
    formData.append('file', file);
    formData.append('format', format);
    formData.append('model', model);

    try {
      const response = await fetch(`${API_BASE}/process`, {
        method: 'POST',
        body: formData,
        headers: {
          'ngrok-skip-browser-warning': 'true'
        }
      });

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.detail || 'Failed to process document');
      }

      if (format === 'csv') {
        const text = await response.text();
        setCsvContent(text);
        
        // Auto trigger download for CSV
        const blob = new Blob([text], { type: 'text/csv' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `processed_${file.name.split('.')[0]}.csv`;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);
        
        // Parse CSV to extract validation status for visual banners
        const lines = text.trim().split('\n');
        let parsedResult = {
          file_path: file.name,
          extraction_success: true,
          processed_at: new Date().toISOString()
        };
        
        if (lines.length >= 2) {
          const headers = parseCSVLine(lines[0]);
          const values = parseCSVLine(lines[1]);
          
          const getVal = (key) => {
            const idx = headers.indexOf(key);
            return idx !== -1 ? values[idx] : null;
          };
          
          parsedResult.address_validation = {
            is_address_valid: getVal('is_address_valid') === 'True',
            validation_error_message: getVal('validation_error_message') || '',
            address_match_confidence: parseFloat(getVal('address_match_confidence') || '0')
          };
          
          parsedResult.flagged_for_manual_review = getVal('flagged_for_manual_review') === 'True';
          const reasonsStr = getVal('flagged_reasons') || '';
          parsedResult.flagged_reasons = reasonsStr ? reasonsStr.split('; ') : [];
        }
        
        setResult(parsedResult);
        setActiveTab('code'); // Switch to CSV table view by default
      } else {
        const json = await response.json();
        setResult(json);
      }
    } catch (error) {
      console.error(error);
      alert(`Error processing form: ${error.message}`);
    } finally {
      setLoading(false);
    }
  };

  const handleCopyCode = () => {
    const textToCopy = format === 'json' ? JSON.stringify(result, null, 2) : csvContent;
    navigator.clipboard.writeText(textToCopy);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="app-container">
      {/* Header */}
      <header className="header">
        <h1>Scanned Registration Form Processor</h1>
        <p>Vision OCR Extraction, Transliteration, and India Post Address Verification API</p>
      </header>

      {/* Main Grid */}
      <main className="grid-layout">
        
        {/* Left Column: Upload and Settings */}
        <div className="left-column">
          
          {/* Upload Panel */}
          <section 
            className={`glass-panel ${dragOver ? 'dragover' : ''}`}
            onDragOver={handleDragOver}
            onDragLeave={handleDragLeave}
            onDrop={handleDrop}
            onClick={() => document.getElementById('file-input').click()}
          >
            <input 
              id="file-input"
              type="file" 
              accept=".png,.jpg,.jpeg,.pdf"
              style={{ display: 'none' }}
              onChange={handleFileChange}
            />
            
            {!file ? (
              <div className="upload-zone">
                <div className="upload-icon">
                  <svg width="24" height="24" fill="none" stroke="currentColor" strokeWidth="2" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" d="M7 16a4 4 0 01-.88-7.903A5 5 0 1115.9 6L16 6a5 5 0 011 9.9M15 13l-3-3m0 0l-3 3m3-3v12" />
                  </svg>
                </div>
                <div>
                  <p style={{ fontWeight: 600, fontSize: '1rem', marginBottom: '4px' }}>Drag and drop your file here</p>
                  <p style={{ color: 'var(--text-muted)', fontSize: '0.85rem' }}>Supports PNG, JPG, JPEG, or PDF</p>
                </div>
              </div>
            ) : (
              <div className="preview-container">
                {isPdf ? (
                  <div className="pdf-placeholder">
                    <svg width="24" height="24" fill="none" stroke="currentColor" strokeWidth="2" viewBox="0 0 24 24" style={{ color: 'var(--color-rose)' }}>
                      <path strokeLinecap="round" strokeLinejoin="round" d="M7 21h10a2 2 0 002-2V9.414a1 1 0 00-.293-.707l-5.414-5.414A1 1 0 0012.586 3H7a2 2 0 00-2 2v14a2 2 0 002 2z" />
                    </svg>
                    <span>{file.name} (PDF Document)</span>
                  </div>
                ) : (
                  <img src={previewUrl} alt="Form preview" className="preview-img" />
                )}
                <button type="button" className="remove-file-btn" onClick={handleRemoveFile}>
                  <svg width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
                  </svg>
                </button>
              </div>
            )}
          </section>

          {/* Settings Panel */}
          <section className="glass-panel">
            <div className="form-group">
              <label>OCR Vision Model</label>
              <select 
                className="select-control" 
                value={model} 
                onChange={(e) => setModel(e.target.value)}
                disabled={loading}
              >
                {models.map((m) => {
                  const modelName = typeof m === 'object' ? m.name : m;
                  const isPublic = typeof m === 'object' ? m.type === 'public' : modelName.startsWith('gemini');
                  const badge = isPublic ? '☁️ Public Cloud' : '🔒 Private Local';
                  return (
                    <option key={modelName} value={modelName}>
                      {modelName} ({badge})
                    </option>
                  );
                })}
              </select>
            </div>

            <div className="form-group">
              <label>Output Serialization Format</label>
              <div className="toggle-group">
                <button 
                  type="button" 
                  className={`toggle-btn ${format === 'json' ? 'active' : ''}`}
                  onClick={() => setFormat('json')}
                  disabled={loading}
                >
                  JSON
                </button>
                <button 
                  type="button" 
                  className={`toggle-btn ${format === 'csv' ? 'active' : ''}`}
                  onClick={() => setFormat('csv')}
                  disabled={loading}
                >
                  CSV
                </button>
              </div>
            </div>

            <button 
              type="button" 
              className="btn-submit" 
              onClick={handleProcessSubmit}
              disabled={!file || loading}
            >
              {loading ? (
                <>
                  <div className="spinner"></div>
                  <span>Extracting Fields...</span>
                </>
              ) : (
                <>
                  <svg width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" d="M13 10V3L4 14h7v7l9-11h-7z" />
                  </svg>
                  <span>Process Document</span>
                </>
              )}
            </button>
          </section>

        </div>

        {/* Right Column: Visualization Panel */}
        <div className="right-column glass-panel glow">
          
          {/* Loading Overlay / Shimmer */}
          {loading && (
            <div className="placeholder-text animate-fade-in">
              <div className="spinner" style={{ width: '48px', height: '48px', margin: '0 auto 20px', borderTopColor: 'var(--color-indigo)' }}></div>
              <h3 style={{ fontSize: '1.2rem', marginBottom: '8px', color: 'var(--text-primary)' }}>Analyzing Handwriting...</h3>
              <p style={{ color: 'var(--text-muted)' }}>Using local Ollama Vision to transcribe, translate, and cross-reference with India Post registry.</p>
            </div>
          )}

          {/* Empty Placeholder */}
          {!loading && !result && (
            <div className="placeholder-text">
              <svg width="64" height="64" fill="none" stroke="currentColor" strokeWidth="1.5" viewBox="0 0 24 24" style={{ color: 'var(--text-muted)', marginBottom: '16px' }}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
              </svg>
              <h3>No Document Processed</h3>
              <p>Upload a registration form on the left and click "Process Document" to view extracted details.</p>
            </div>
          )}

          {/* Results Render */}
          {!loading && result && (
            <div className="animate-fade-in">
              
              {/* Address Validation Status Banner */}
              {result.address_validation && (
                <div className={`status-banner ${result.address_validation.is_address_valid ? 'valid' : 'invalid'}`}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                    {result.address_validation.is_address_valid ? (
                      <svg width="24" height="24" fill="none" stroke="currentColor" strokeWidth="2" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
                      </svg>
                    ) : (
                      <svg width="24" height="24" fill="none" stroke="currentColor" strokeWidth="2" viewBox="0 0 24 24">
                        <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
                      </svg>
                    )}
                    <div>
                      <p style={{ fontWeight: 600 }}>
                        {result.address_validation.is_address_valid 
                          ? 'Postal Address Verified' 
                          : 'Postal Address Mismatch'}
                      </p>
                      <p style={{ fontSize: '0.85rem', opacity: 0.85 }}>
                        {result.address_validation.is_address_valid 
                          ? `Match Confidence: ${(result.address_validation.address_match_confidence * 100).toFixed(0)}%`
                          : result.address_validation.validation_error_message || 'Fuzzy address lookup failed'}
                      </p>
                    </div>
                  </div>
                  <span className={`status-badge ${result.address_validation.is_address_valid ? 'emerald' : 'rose'}`}>
                    {result.address_validation.is_address_valid ? 'Verified' : 'Flagged'}
                  </span>
                </div>
              )}

              {/* Flagged Alert Banner */}
              {result.flagged_for_manual_review && (
                <div className="alert-flag">
                  <h4>
                    <svg width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z" />
                    </svg>
                    Manual Review Flagged ({result.flagged_reasons.length} Issues)
                  </h4>
                  <ul>
                    {result.flagged_reasons.map((reason, idx) => (
                      <li key={idx}>{reason}</li>
                    ))}
                  </ul>
                </div>
              )}

              {/* View Tabs */}
              <div className="tabs-header">
                {format === 'json' && (
                  <button 
                    type="button" 
                    className={`tab-btn ${activeTab === 'visual' ? 'active' : ''}`}
                    onClick={() => setActiveTab('visual')}
                  >
                    Structured View
                  </button>
                )}
                <button 
                  type="button" 
                  className={`tab-btn ${activeTab === 'code' ? 'active' : ''}`}
                  onClick={() => setActiveTab('code')}
                >
                  {format === 'csv' ? 'Table View' : 'Raw JSON View'}
                </button>
              </div>

              {/* Visual Card View */}
              {activeTab === 'visual' && result.data && (
                <div className="results-grid">
                  
                  {/* Personal details card */}
                  <div className="section-card">
                    <h3>Personal Details</h3>
                    <div className="data-row">
                      <span className="data-label">First Name</span>
                      <CopyableValue value={result.data.personal_details.first_name} />
                    </div>
                    <div className="data-row">
                      <span className="data-label">Middle Name</span>
                      <CopyableValue value={result.data.personal_details.middle_name} />
                    </div>
                    <div className="data-row">
                      <span className="data-label">Last Name</span>
                      <CopyableValue value={result.data.personal_details.last_name} />
                    </div>
                    <div className="data-row">
                      <span className="data-label">Gender</span>
                      <CopyableValue value={result.data.personal_details.gender} />
                    </div>
                    <div className="data-row">
                      <span className="data-label">Birth Date</span>
                      <CopyableValue 
                        value={
                          result.data.personal_details.dob_day 
                            ? `${result.data.personal_details.dob_day}-${result.data.personal_details.dob_month}-${result.data.personal_details.dob_year}`
                            : null
                        } 
                      />
                    </div>
                    <div className="data-row">
                      <span className="data-label">Marital Status</span>
                      <CopyableValue value={result.data.personal_details.marital_status} />
                    </div>
                    <div className="data-row">
                      <span className="data-label">Religion</span>
                      <CopyableValue value={result.data.personal_details.religion} />
                    </div>
                  </div>

                  {/* Contact Info card */}
                  <div className="section-card">
                    <h3>Contact Information</h3>
                    <div className="data-row">
                      <span className="data-label">Email ID</span>
                      <CopyableValue value={result.data.contact_information.email_id} style={{ fontSize: '0.85rem' }} />
                    </div>
                    <div className="data-row">
                      <span className="data-label">Mobile Number</span>
                      <CopyableValue value={result.data.contact_information.mobile_number} />
                    </div>
                    <div className="data-row">
                      <span className="data-label">WhatsApp Number</span>
                      <CopyableValue value={result.data.contact_information.whatsapp_number} />
                    </div>
                    <div className="data-row">
                      <span className="data-label">Same Number</span>
                      <CopyableValue value={result.data.contact_information.whatsapp_same_as_mobile ? 'Yes' : 'No'} />
                    </div>
                    <div className="data-row">
                      <span className="data-label">Country</span>
                      <CopyableValue value={result.data.contact_information.country} />
                    </div>
                  </div>

                  {/* Address card */}
                  <div className="section-card" style={{ gridColumn: 'span 2' }}>
                    <h3>Residential Information</h3>
                    <div style={{ display: 'grid', gridTemplateColumns: '120px 1fr', gap: '12px', marginBottom: '12px' }}>
                      <span className="data-label">Address Line</span>
                      <CopyableValue value={result.data.residential_information.address_line} style={{ textAlign: 'right' }} />
                    </div>
                    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr', gap: '16px', borderTop: '1px solid rgba(255,255,255,0.05)', paddingTop: '12px' }}>
                      <div>
                        <p className="data-label" style={{ fontSize: '0.8rem', marginBottom: '4px' }}>City/Village</p>
                        <CopyableValue value={result.data.residential_information.city} style={{ fontSize: '0.95rem' }} />
                      </div>
                      <div>
                        <p className="data-label" style={{ fontSize: '0.8rem', marginBottom: '4px' }}>State</p>
                        <CopyableValue value={result.data.residential_information.state} style={{ fontSize: '0.95rem' }} />
                      </div>
                      <div>
                        <p className="data-label" style={{ fontSize: '0.8rem', marginBottom: '4px' }}>Pincode</p>
                        <CopyableValue value={result.data.residential_information.pincode} style={{ fontSize: '0.95rem' }} />
                      </div>
                    </div>
                  </div>

                  {/* Professional details card */}
                  <div className="section-card" style={{ gridColumn: 'span 2' }}>
                    <h3>Professional & General Details</h3>
                    <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '20px' }}>
                      <div>
                        <div className="data-row" style={{ borderBottom: '1px solid rgba(255,255,255,0.02)', paddingBottom: '6px' }}>
                          <span className="data-label">Education</span>
                          <CopyableValue value={result.data.professional_details.education} />
                        </div>
                        <div className="data-row">
                          <span className="data-label">Profession</span>
                          <CopyableValue value={result.data.professional_details.profession} />
                        </div>
                      </div>
                      <div>
                        <div className="data-row" style={{ borderBottom: '1px solid rgba(255,255,255,0.02)', paddingBottom: '6px' }}>
                          <span className="data-label">Mother Tongue</span>
                          <CopyableValue value={result.data.professional_details.mother_tongue} />
                        </div>
                        <div className="data-row">
                          <span className="data-label">Info Source</span>
                          <CopyableValue value={result.data.professional_details.info_source_tejgyan} />
                        </div>
                      </div>
                    </div>
                  </div>

                </div>
              )}

              {/* Raw JSON / CSV Code view */}
              {activeTab === 'code' && (
                <div className="code-container" style={{ position: 'relative', display: 'flex', flexDirection: 'column', gap: '16px' }}>
                  <div className="code-actions" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', borderBottom: '1px solid var(--border-color)', paddingBottom: '12px' }}>
                    <span style={{ fontSize: '0.9rem', color: 'var(--text-muted)' }}>
                      {format === 'csv' ? 'Visualized Spreadsheet Data' : 'Raw Response Payload'}
                    </span>
                    <div style={{ display: 'flex', gap: '8px' }}>
                      <button 
                        type="button" 
                        className="btn-copy" 
                        style={{ position: 'static' }}
                        onClick={() => {
                          const content = format === 'json' ? JSON.stringify(result, null, 2) : csvContent;
                          const mime = format === 'json' ? 'application/json' : 'text/csv';
                          const ext = format === 'json' ? 'json' : 'csv';
                          const blob = new Blob([content], { type: mime });
                          const url = URL.createObjectURL(blob);
                          const a = document.createElement('a');
                          a.href = url;
                          a.download = `processed_${file ? file.name.split('.')[0] : 'document'}.${ext}`;
                          document.body.appendChild(a);
                          a.click();
                          document.body.removeChild(a);
                          URL.revokeObjectURL(url);
                        }}
                      >
                        Download {format.toUpperCase()}
                      </button>
                      <button type="button" className="btn-copy" style={{ position: 'static' }} onClick={handleCopyCode}>
                        {copied ? 'Copied!' : 'Copy Code'}
                      </button>
                    </div>
                  </div>

                  {format === 'json' ? (
                    <pre className="code-content" style={{ marginTop: 0 }}>
                      <code>
                        {JSON.stringify(result, null, 2)}
                      </code>
                    </pre>
                  ) : (
                    (() => {
                      if (!csvContent) return <p style={{ color: 'var(--text-muted)' }}>No CSV data loaded.</p>;
                      const lines = csvContent.trim().split('\n');
                      if (lines.length === 0) return <p style={{ color: 'var(--text-muted)' }}>Empty CSV data.</p>;
                      const headers = parseCSVLine(lines[0]);
                      const rows = lines.slice(1).map(line => parseCSVLine(line)).filter(row => row.length > 0 && row.some(cell => cell !== ''));
                      
                      return (
                        <div className="table-responsive-wrapper" style={{ maxHeight: '350px', overflow: 'auto', border: '1px solid var(--border-color)', borderRadius: '6px', background: '#03050b' }}>
                          <table className="csv-preview-table" style={{ width: '100%', borderCollapse: 'collapse', fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
                            <thead>
                              <tr style={{ background: 'var(--bg-secondary)', borderBottom: '2px solid var(--border-color)', position: 'sticky', top: 0, zIndex: 1 }}>
                                {headers.map((h, i) => (
                                  <th key={i} style={{ padding: '8px 12px', textAlign: 'left', fontWeight: 600, whiteSpace: 'nowrap', borderRight: '1px solid var(--border-color)', color: 'var(--text-primary)' }}>
                                    {h}
                                  </th>
                                ))}
                              </tr>
                            </thead>
                            <tbody>
                              {rows.map((row, rowIndex) => (
                                <tr key={rowIndex} style={{ borderBottom: '1px solid rgba(255,255,255,0.05)', background: rowIndex % 2 === 0 ? 'transparent' : 'rgba(255,255,255,0.01)' }}>
                                  {row.map((cell, cellIndex) => (
                                    <td key={cellIndex} style={{ padding: '8px 12px', whiteSpace: 'nowrap', borderRight: '1px solid rgba(255,255,255,0.05)' }}>
                                      {cell}
                                    </td>
                                  ))}
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      );
                    })()
                  )}
                </div>
              )}

            </div>
          )}

        </div>

      </main>
    </div>
  );
}

export default App;
