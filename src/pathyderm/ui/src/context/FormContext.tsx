import React, { createContext, useContext, useState, useCallback, ReactNode, useEffect } from 'react';
import { formsAPI, folderAPI, userAPI } from '../services/api';
import { toast } from 'sonner';

interface FormField {
    id: string;
    type: string;
    name: string;
    label: string;
    placeholder?: string;
    required?: boolean;
    options?: string[];
    schema?: any[]; // for entity_list
}

interface Form {
    id: string;
    user_id: string;
    folder_id: string | null;
    name: string;
    description: string | null;
    logo_url: string | null;
    theme_color: string;
    is_public: boolean;
    is_active: boolean;
    schema: FormField[];
    settings: any;
    created_at: string;
    updated_at: string;
}

interface FolderOption {
    label: string;
    value: string;
}

interface FormContextType {
    forms: Form[];
    selectedForm: Form | null;
    folders: FolderOption[];
    isLoading: boolean;
    isDirty: boolean;

    // Actions
    setIsDirty: (dirty: boolean) => void;
    loadInitialData: () => Promise<void>;
    loadForms: (folderId?: string | null) => Promise<void>;
    setSelectedForm: (form: Form | null) => void;
    createForm: (data: any) => Promise<Form | null>;
    updateForm: (id: string, data: any) => Promise<Form | null>;
    deleteForm: (id: string) => Promise<boolean>;
}

const FormContext = createContext<FormContextType | undefined>(undefined);

export const FormProvider: React.FC<{ children: ReactNode }> = ({ children }) => {
    const [forms, setForms] = useState<Form[]>([]);
    const [selectedForm, setSelectedForm] = useState<Form | null>(null);
    const [folders, setFolders] = useState<FolderOption[]>([]);
    const [isLoading, setIsLoading] = useState(false);
    const [isDirty, setIsDirty] = useState(false);

    const loadForms = useCallback(async (folderId: string | null = null) => {
        setIsLoading(true);
        try {
            const res = await formsAPI.getForms(folderId);
            setForms(res.data);

            // If we had a selected form, update it from the fresh list or deselect if not found
            if (selectedForm) {
                const updated = res.data.find((f: Form) => f.id === selectedForm.id);
                if (updated && JSON.stringify(updated) !== JSON.stringify(selectedForm)) {
                    setSelectedForm(updated);
                    setIsDirty(false); // Reset dirty state on fresh load
                } else if (!updated) {
                    setSelectedForm(null);
                    setIsDirty(false);
                }
            }
        } catch (error: any) {
            console.error("Error loading forms:", error);
            toast.error("Error loading forms");
        } finally {
            setIsLoading(false);
        }
    }, [selectedForm]);

    const loadInitialData = useCallback(async () => {
        setIsLoading(true);
        try {
            const [foldersRes, settingsRes] = await Promise.all([
                folderAPI.getFolders(),
                userAPI.getAPISettings()
            ]);

            if (foldersRes.data && Array.isArray(foldersRes.data.folders)) {
                setFolders(foldersRes.data.folders.map((f: any) => ({ label: f.name, value: f.id })));
            } else {
                setFolders([]);
            }



            await loadForms(null);
        } catch (error: any) {
            console.error("Error loading initial data:", error);
        } finally {
            setIsLoading(false);
        }
    }, [loadForms]);

    const createForm = async (data: any): Promise<Form | null> => {
        try {
            const res = await formsAPI.createForm(data);
            const newForm = res.data;
            setForms(prev => [newForm, ...prev]);
            setSelectedForm(newForm);
            setIsDirty(false);
            toast.success("Form created successfully!");
            return newForm;
        } catch (error: any) {
            console.error("Error creating form:", error);
            toast.error("Error creating form.");
            return null;
        }
    };

    const updateForm = async (id: string, data: any): Promise<Form | null> => {
        try {
            const res = await formsAPI.updateForm(id, data);
            const updatedForm = res.data;
            setForms(prev => prev.map(f => f.id === id ? updatedForm : f));
            if (selectedForm?.id === id) {
                setSelectedForm(updatedForm);
                setIsDirty(false);
            }
            toast.success("Form's up!");
            return updatedForm;
        } catch (error: any) {
            console.error("Error updating form:", error.response?.data || error);
            const err_msg = error.response?.data?.detail ? JSON.stringify(error.response.data.detail) : "Could not update the form.";
            toast.error(err_msg);
            return null;
        }
    };

    const deleteForm = async (id: string): Promise<boolean> => {
        try {
            await formsAPI.deleteForm(id);
            setForms(prev => prev.filter(f => f.id !== id));
            if (selectedForm?.id === id) {
                setSelectedForm(null);
            }
            toast.success("Deleted form successfully.");
            return true;
        } catch (error: any) {
            console.error("Error deleting form:", error);
            toast.error("Error deleting form.");
            return false;
        }
    };

    const contextValue = React.useMemo(() => ({
        forms,
        selectedForm,
        folders,
        isLoading,

        isDirty,
        setIsDirty,
        loadInitialData,
        loadForms,
        setSelectedForm,
        createForm,
        updateForm,
        deleteForm
    }), [forms, selectedForm, folders, isLoading, isDirty, loadInitialData, loadForms]);

    return (
        <FormContext.Provider value={contextValue}>
            {children}
        </FormContext.Provider>
    );
};

export const useForm = () => {
    const context = useContext(FormContext);
    if (context === undefined) {
        throw new Error('useForm must be used within a FormProvider');
    }
    return context;
};
