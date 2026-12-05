import React from 'react';

interface CitationButtonProps {
    index: number | string; // The number displayed in the button (e.g., 1, 2, 3)
    filename: string;
    page: string | number;
    title?: string;
    onClick: (e: React.MouseEvent) => void;
    className?: string;
}

export const CitationButton: React.FC<CitationButtonProps> = ({
    index,
    filename,
    page,
    title,
    onClick,
    className
}) => {
    return (
        <button
            type="button"
            onMouseDown={(e) => {
                e.preventDefault();
                e.stopPropagation();
                onClick(e);
            }}
            className={`inline-flex items-center justify-center min-w-[16px] h-4 ml-0.5 px-1 text-[9px] font-semibold text-white bg-blue-500 rounded-full cursor-pointer hover:bg-blue-600 border-none align-middle transition-colors align-super ${className || ''}`}
            title={title || `View source: ${filename} (p. ${page})`}
        >
            {index}
        </button>
    );
};

export default CitationButton;
