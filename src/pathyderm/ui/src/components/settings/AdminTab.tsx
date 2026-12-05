import React from 'react';
import { Button } from '../UI/UI';
import { Trash2 } from 'lucide-react';

interface AdminTabProps {
    handleCleanup: (target: 'chats' | 'documents' | 'all') => void;
    formValue: any;
    setFormValue: React.Dispatch<React.SetStateAction<any>>;
}

export const AdminTab: React.FC<AdminTabProps> = ({ handleCleanup }) => {
    return (
        <div className="w-full max-w-none space-y-8 min-h-[68vh]" role="tabpanel" aria-label="Administration and safety">

            {/* Danger Zone */}
            <div className="w-full border border-red-200 bg-red-50 p-6 rounded-xl dark:bg-red-900/10 dark:border-red-800">
                <div className="flex items-center gap-2 mb-4 text-red-700 dark:text-red-400">
                    <Trash2 className="w-6 h-6" />
                    <h2 className="text-lg font-semibold uppercase tracking-wider">Danger Zone</h2>
                </div>
                <p className="mb-6 text-sm text-red-600 dark:text-red-300">
                    Destructive actions that cannot be undone. Be extremely careful when using these tools in production.
                </p>
                <div className="flex flex-wrap gap-4">
                    <Button type="button" variant="danger" onClick={() => handleCleanup('chats')}>
                        Delete All Chats
                    </Button>
                    <Button type="button" variant="danger" onClick={() => handleCleanup('documents')}>
                        Delete All Documents
                    </Button>
                    <Button type="button" variant="danger" className="bg-red-800 hover:bg-red-900 ring-2 ring-red-500 ring-offset-2 ring-offset-red-50" onClick={() => handleCleanup('all')}>
                        RESET ENTIRE SYSTEM
                    </Button>
                </div>
            </div>
        </div>
    );
};
