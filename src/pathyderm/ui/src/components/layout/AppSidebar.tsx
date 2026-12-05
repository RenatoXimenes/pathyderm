import React from 'react';

interface AppSidebarProps {
    isOpen: boolean;
    toggleSidebar: () => void;
    children: React.ReactNode;
}

const AppSidebar: React.FC<AppSidebarProps> = ({ isOpen, toggleSidebar, children }) => {
    return (
        <>
            {/* Mobile Overlay */}
            <div
                className={`fixed top-14 bottom-0 left-0 right-0 lg:inset-0 bg-slate-900/20 z-[45] transition-opacity lg:hidden ${isOpen ? 'opacity-100' : 'opacity-0 pointer-events-none'}`}
                onClick={toggleSidebar}
            />

            {/* Sidebar Container */}
            <div
                className={`
          fixed lg:static top-14 bottom-0 lg:inset-y-0 left-0 z-50 lg:z-30
          flex flex-col
          bg-white border-r border-slate-200 dark:bg-slate-950 dark:border-slate-800
          transition-all duration-300 ease-in-out
          w-64
          ${isOpen ? 'translate-x-0' : '-translate-x-full lg:w-0 lg:translate-x-0 lg:overflow-hidden'}
        `}
            >
                {children}
            </div>
        </>
    );
};

export default AppSidebar;
