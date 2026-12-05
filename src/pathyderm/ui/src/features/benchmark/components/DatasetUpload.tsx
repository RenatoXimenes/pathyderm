import React, { useRef, useState } from 'react';
import { Upload, FileArchive, X, CheckCircle } from 'lucide-react';

interface DatasetUploadProps {
  onUpload: (file: File) => Promise<void>;
}

export const DatasetUpload: React.FC<DatasetUploadProps> = ({ onUpload }) => {
  const [isDragging, setIsDragging] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [isUploading, setIsUploading] = useState(false);
  const [uploadStatus, setUploadStatus] = useState<'idle' | 'success' | 'error'>('idle');
  
  const fileInputRef = useRef<HTMLInputElement>(null);

  const handleDragOver = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(true);
  };

  const handleDragLeave = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      handleFileSelection(e.dataTransfer.files[0]);
    }
  };

  const handleFileSelection = (file: File) => {
    if (file.type === 'application/zip' || file.name.endsWith('.zip')) {
      setSelectedFile(file);
      setUploadStatus('idle');
    } else {
      alert('Please select a ZIP file.');
    }
  };

  const handleInputChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      handleFileSelection(e.target.files[0]);
    }
  };

  const handleUploadClick = async () => {
    if (!selectedFile) return;

    setIsUploading(true);
    try {
      await onUpload(selectedFile);
      setUploadStatus('success');
      setSelectedFile(null);
      // Reset success message after 3 seconds
      setTimeout(() => setUploadStatus('idle'), 3000);
    } catch (error) {
      console.error('Upload failed:', error);
      setUploadStatus('error');
    } finally {
      setIsUploading(false);
    }
  };

  const clearSelection = () => {
    setSelectedFile(null);
    setUploadStatus('idle');
    if (fileInputRef.current) fileInputRef.current.value = '';
  };

  return (
    <div className="bg-white p-6 rounded-lg shadow-sm border border-gray-200">
      <div className="flex items-center gap-2 mb-4">
        <Upload className="w-5 h-5 text-blue-600" />
        <h3 className="text-lg font-semibold text-gray-800">Dataset Upload</h3>
      </div>

      <div
        className={`border-2 border-dashed rounded-lg p-8 text-center transition-colors
          ${isDragging ? 'border-blue-500 bg-blue-50' : 'border-gray-300 hover:border-gray-400'}
          ${selectedFile ? 'bg-gray-50' : ''}`}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
      >
        <input
          type="file"
          ref={fileInputRef}
          onChange={handleInputChange}
          accept=".zip"
          className="hidden"
        />

        {!selectedFile ? (
          <div className="space-y-3 cursor-pointer" onClick={() => fileInputRef.current?.click()}>
            <div className="mx-auto w-12 h-12 bg-blue-100 text-blue-600 rounded-full flex items-center justify-center">
              <Upload className="w-6 h-6" />
            </div>
            <div>
              <p className="text-sm font-medium text-gray-900">
                Click to select or drag
              </p>
              <p className="text-xs text-gray-500 mt-1">
                ZIP files containing formatted data
              </p>
            </div>
          </div>
        ) : (
          <div className="flex items-center justify-between bg-white p-3 rounded border border-gray-200 shadow-sm">
            <div className="flex items-center gap-3 overflow-hidden">
              <div className="bg-blue-100 p-2 rounded">
                <FileArchive className="w-5 h-5 text-blue-600" />
              </div>
              <div className="text-left overflow-hidden">
                <p className="text-sm font-medium text-gray-900 truncate max-w-[200px]">
                  {selectedFile.name}
                </p>
                <p className="text-xs text-gray-500">
                  {(selectedFile.size / (1024 * 1024)).toFixed(2)} MB
                </p>
              </div>
            </div>
            <button
              onClick={clearSelection}
              disabled={isUploading}
              className="p-1 hover:bg-gray-100 rounded-full text-gray-500 transition-colors"
            >
              <X className="w-5 h-5" />
            </button>
          </div>
        )}
      </div>

      {selectedFile && (
        <button
          onClick={handleUploadClick}
          disabled={isUploading}
          className={`mt-4 w-full py-2 px-4 rounded-md text-white font-medium flex items-center justify-center gap-2
            ${isUploading ? 'bg-blue-400 cursor-not-allowed' : 'bg-blue-600 hover:bg-blue-700'}`}
        >
          {isUploading ? (
            <>
              <div className="animate-spin rounded-full h-4 w-4 border-2 border-white border-t-transparent" />
              Uploading...
            </>
          ) : (
            <>Send File</>
          )}
        </button>
      )}

      {uploadStatus === 'success' && (
        <div className="mt-4 p-3 bg-green-50 text-green-700 text-sm rounded-md flex items-center gap-2">
          <CheckCircle className="w-4 h-4" />
          Upload successfully accomplished!
        </div>
      )}
      
      {uploadStatus === 'error' && (
        <div className="mt-4 p-3 bg-red-50 text-red-700 text-sm rounded-md">
          Error while uploading. Try again.
        </div>
      )}
    </div>
  );
};
