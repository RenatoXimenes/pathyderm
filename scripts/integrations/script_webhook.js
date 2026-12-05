function doPost(e) {
    var response = {
        status: 'success',
        message: 'Operação realizada com sucesso'
    };

    try {
        // 1. Initial validation
        if (!e.postData || !e.postData.contents) {
            throw new Error("Nenhum dado recebido no corpo da requisição.");
        }

        var requestData = JSON.parse(e.postData.contents);
        var action = requestData.action || 'createDocument'; // Default to createDocument for backward compatibility

        if (action === 'extractVariables') {
            // --- VARIABLE EXTRACTION ---
            var templateId = requestData.templateId;
            if (!templateId) throw new Error("Template ID é obrigatório para extração.");

            var doc = DocumentApp.openById(templateId);
            var body = doc.getBody();
            var text = body.getText();

            // Regex to find {{variavel}}
            var regex = /{{(.*?)}}/g;
            var matches = [];
            var match;

            while ((match = regex.exec(text)) !== null) {
                // Removes extra whitespaces from variable name
                var varName = match[1].trim();
                if (varName && matches.indexOf(varName) === -1) {
                    matches.push(varName);
                }
            }

            response.variables = matches;
            response.message = "Variáveis extraídas com sucesso: " + matches.length;

        } else {
            // --- CREATION OF DOCUMENT (Original Logic) ---

            // Template ID (Your template file)
            var templateId = requestData.templateId;

            // Destination Folder ID (Your folder)
            var folderId = requestData.folderId || "1fjiRcdboiCOcxGwKUvMZkPs9nDRBoFdo";

            // New File Name
            var newFileName = requestData.fileName;

            // --- CREATION LOGIC (DriveApp) ---

            var templateFile = DriveApp.getFileById(templateId);
            var destinationFolder;

            try {
                // CORRECTION: Try to pick up the folder directly if the ID exists
                if (folderId) {
                    destinationFolder = DriveApp.getFolderById(folderId);
                } else {
                    destinationFolder = DriveApp.getRootFolder();
                }
            } catch (err) {
                // If the ID is wrong or without permission, save at the root so you don't lose the file
                destinationFolder = DriveApp.getRootFolder();
                response.warning = "Pasta não encontrada, salvo na raiz. Erro: " + err.toString();
            }

            // Creates copy in the correct folder
            var newFile = templateFile.makeCopy(newFileName, destinationFolder);
            var newDocId = newFile.getId();

            // --- EDITION LOGIC (DocumentApp) ---

            // Opens copy for editing
            var doc = DocumentApp.openById(newDocId);
            var body = doc.getBody();

            // Data to fill in
            var dataToFill = requestData.data || requestData;

            // Replacement loop
            for (var key in dataToFill) {
                // Ignore configuration keys
                if (key === 'templateId' || key === 'folderId' || key === 'fileName' || key === 'action') continue;

                var value = dataToFill[key];
                var placeholder = "{{" + key + "}}";

                // Replace in text
                body.replaceText(placeholder, value);
            }

            doc.saveAndClose();

            // Returns data
            response.docUrl = doc.getUrl();
            response.docId = newDocId;
            response.folderName = destinationFolder.getName();
            response.message = 'Documento criado com sucesso';
        }

    } catch (error) {
        response.status = 'error';
        response.message = error.toString();

        return ContentService.createTextOutput(JSON.stringify(response))
            .setMimeType(ContentService.MimeType.JSON);
    }

    return ContentService.createTextOutput(JSON.stringify(response))
        .setMimeType(ContentService.MimeType.JSON);
}