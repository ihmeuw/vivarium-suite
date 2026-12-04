def call() {
    // Return a map of functions that can be accessed
    return [
        runDebugInfo: this.&runDebugInfo,
        loadSharedFiles: this.&loadSharedFiles,
        buildEnvironment: this.&buildEnvironment,
        installPackage: this.&installPackage,
        syncEnvironment: this.&syncEnvironment,
        checkFormatting: this.&checkFormatting,
        runTests: this.&runTests,
        buildDocs: this.&buildDocs,
        testDocs: this.&testDocs,
        deployPackage: this.&deployPackage,
        deployDocs: this.&deployDocs,
        cleanup: this.&cleanup,
        cleanupDebug: this.&cleanupDebug
    ]
}

// Individual function implementations
def runDebugInfo(Map skipEval = [:]) {
    stage("Debug Info - Python ${PYTHON_VERSION}") {

        echo "Jenkins pipeline run timestamp: ${env.TIMESTAMP}"
        
        // Display parameters used.
        echo """Parameters:
        FORCE_DEPLOY: ${params.FORCE_DEPLOY}
        RUN_SLOW: ${params.RUN_SLOW}
        RUN_WEEKLY: ${params.RUN_WEEKLY}
        SLACK_TO: ${params.SLACK_TO}
        DEBUG: ${params.DEBUG}
        FORCE_FULL_BUILD: ${params.FORCE_FULL_BUILD}"""

        // Display environment variables from Jenkins.
        echo """Environment:
        NODE_NAME:      '${NODE_NAME}'
        EXECUTOR_NUMBER: '${EXECUTOR_NUMBER}'
        ACTIVATE:       '${ACTIVATE}'
        BUILD_NUMBER:   '${BUILD_NUMBER}'
        BRANCH:         '${BRANCH}'
        CONDARC:        '${CONDARC}'
        CONDA_BIN_PATH: '${CONDA_BIN_PATH}'
        CONDA_ENV_NAME: '${CONDA_ENV_NAME}'
        CONDA_ENV_PATH: '${CONDA_ENV_PATH}'
        GIT_BRANCH:     '${GIT_BRANCH}'
        JOB_NAME:       '${JOB_NAME}'
        WORKSPACE:      '${WORKSPACE}'
        XDG_CACHE_HOME: '${XDG_CACHE_HOME}'
        IS_CRON:        '${IS_CRON}'
        IS_NEW_COMMIT:  '${IS_NEW_COMMIT}'
        CRON_SCHEDULE:  '${env.CRON_SCHEDULE}'
        GIT_COMMIT:     '${env.GIT_COMMIT}'
        GIT_PREVIOUS_COMMIT: '${env.GIT_PREVIOUS_COMMIT}'
        """
        
        // Display skip evaluation results (evaluated after checkout)
        if (skipEval) {
            echo """Skip Evaluation:
        previousBuildPassed:   ${skipEval.previousBuildPassed}
        isDocOnlyChange:       ${skipEval.isDocOnlyChange}
        isChangelogOnlyChange: ${skipEval.isChangelogOnlyChange}
        canSkipFullBuild:      ${skipEval.canSkipFullBuild}
        skipForDocOnly:        ${skipEval.skipForDocOnly}
        skipForChangelogOnly:  ${skipEval.skipForChangelogOnly}
        """
        }
    }
}

// Runs a closure in the package subdirectory for monorepo builds, or "." for single-repo builds.
def withWorkingDirectory(Closure body) {
    def subdir = env.PACKAGE_SUBDIR ?: get_package_subdir()
    echo "Working directory: ${subdir ?: 'repo root'}"
    dir(subdir ?: '.') {
        body()
    }
}

def loadSharedFiles() {
    stage("Load Shared Files") {
        withWorkingDirectory {
            load_shared_files()
        }
    }
}

def buildEnvironment() {
    stage("Build Environment - Python ${PYTHON_VERSION}") {
        withWorkingDirectory {
            if (params.DEBUG) {
                echo "working directory: ${pwd()}"
                sh 'ls -la'
            }
            // The env should have been cleaned out after the last build, but delete it again
            // here just to be safe.
            sh "rm -rf ${CONDA_ENV_PATH}"
            sh "${env.ACTIVATE_BASE} && make create-env PYTHON_VERSION=${PYTHON_VERSION}"
            // Install uv once in the fixed UV_BIN_DIR, and link it into the env's bin.
            // ACTIVATE then puts uv on PATH for make install and later stages.
            String uv = install_uv(env.UV_BIN_DIR)
            sh "ln -sf '${uv}' '${CONDA_ENV_PATH}/bin/uv'"
            // open permissions for test users to create file in workspace
            sh "chmod 777 ${WORKSPACE}"
        }
    }
}

def installPackage(String env_reqs = "", boolean useCache = false) {
    // env_reqs selects which pyproject.toml extra `make install` pulls in.
    // Callers in reusable_pipeline.groovy: "" (leaves base.mk's "dev" default for
    // standalone repos), "ci_jenkins" (monorepo libs), or "docs" (doc-only skip path).
    env_reqs = env_reqs ? "ENV_REQS=${env_reqs}" : ""
    // Respect the IHME_PYPI env override (matching base.mk) so a caller that
    // disables artifactory access via env.IHME_PYPI='' isn't silently re-pointed
    // at the production index by the second pip install below. Defaults to the
    // canonical artifactory URL when unset, preserving prior behavior.
    String ihmePypi = env.IHME_PYPI ?: 'https://artifactory.ihme.washington.edu/artifactory/api/pypi/pypi-shared/'
    String extraIndex = ihmePypi ? "--extra-index-url ${ihmePypi}simple/ --index-strategy unsafe-best-match" : ""
    // Use pip cache only on push/PR
    String noCache = useCache ? "" : "--no-cache"
    String uvFlags = noCache ? "UV_FLAGS='${noCache}'" : ""
    stage("Install Package - Python ${PYTHON_VERSION}") {
        withWorkingDirectory {
            sh "${ACTIVATE} && make install ${env_reqs} ${uvFlags} && uv pip install . ${extraIndex} ${noCache}"
        }
    }
}

// Build the environment from the repo's uv.lock, in place of buildEnvironment and
// installPackage. The venv goes at CONDA_ENV_PATH, so ACTIVATE and cleanup find it there.
def syncEnvironment(String env_reqs = "", boolean useCache = false, String gitCredentialsId = "") {
    // Unlike installPackage, an empty env_reqs means no extras. A dev dependency
    // group is still installed, because uv sync includes it by default.
    String extras = env_reqs.split(',').collect { it.trim() }.findAll { it }.collect { "--extra ${it}" }.join(' ')
    String noCache = useCache ? "" : "--no-cache"
    stage("Sync Environment - Python ${PYTHON_VERSION}") {
        withWorkingDirectory {
            if (!fileExists('uv.lock')) {
                error("uv_lock is set, but there is no uv.lock in ${pwd()}.")
            }
            sh "rm -rf ${CONDA_ENV_PATH}"
            // UV_BIN_DIR is a fixed directory, so later builds reuse this uv.
            String uv = install_uv(env.UV_BIN_DIR)
            withEnv([
                "UV_PROJECT_ENVIRONMENT=${CONDA_ENV_PATH}",
                // The cache and the venv can be on different filesystems.
                "UV_LINK_MODE=copy",
                "UV_PYTHON_PREFERENCE=only-managed",
                // Without this, installing a Python also writes a python3.X link into
                // the service account's ~/.local/bin.
                "UV_PYTHON_INSTALL_BIN=0",
            ]) {
                sh "${uv} python install ${PYTHON_VERSION}"
                // --locked fails the build if uv.lock does not match pyproject.toml.
                // --no-editable keeps a regular install, so Slurm workers do not read
                // the build node's workspace.
                String sync = "${uv} sync --locked --no-editable --python ${PYTHON_VERSION} ${extras} ${noCache}"
                if (gitCredentialsId) {
                    // uv clones git sources with the git CLI, which reads the
                    // credential through the GIT_ASKPASS that this binding sets.
                    withCredentials([gitUsernamePassword(credentialsId: gitCredentialsId)]) {
                        sh sync
                    }
                } else {
                    sh sync
                }
            }
            // open permissions for test users to create file in workspace
            sh "chmod 777 ${WORKSPACE}"
        }
    }
}

// Run a check command. Unless FAIL_FAST is set, a failure marks the stage and build
// as failed but lets later checks run, so one build reports every failing check.
def runCheck(String command) {
    if (params.FAIL_FAST) {
        sh command
    } else {
        catchError(buildResult: 'FAILURE', stageResult: 'FAILURE') {
            sh command
        }
    }
}

def checkFormatting() {
    stage("Check Formatting - Python ${PYTHON_VERSION}") {
        withWorkingDirectory {
            script {
                runCheck("${ACTIVATE} && make lint")
                runCheck("${ACTIVATE} && make mypy-if-typed")
            }
        }
    }
}

def runTests(List test_types, boolean runWeekly) {
    stage("Run Tests - Python ${PYTHON_VERSION}") {
        withWorkingDirectory {
            script {
                def full_name = { test_type ->
                    if (test_type == 'e2e') {
                        return "End-to-End"
                    } else {
                        return test_type.capitalize()
                    }
                }
                def parallelTests = test_types.collectEntries {
                    ["${full_name(it)} Tests" : {
                        stage("Run ${full_name(it)} Tests - Python ${PYTHON_VERSION}") {
                            runCheck("${ACTIVATE} && make ${it}${(env.IS_CRON.toBoolean() || params.RUN_SLOW) ? ' RUNSLOW=1' : ''}${runWeekly ? ' RUNWEEKLY=1' : ''}")
                        }
                    }]
                }
                parallelTests.failFast = (params.FAIL_FAST == true)
                parallel parallelTests
            }
        }
    }
}

def buildDocs() {
    stage("Build Docs - Python ${PYTHON_VERSION}") {
        withWorkingDirectory {
            runCheck("${ACTIVATE} && make build-docs")
        }
    }
}

def testDocs() {
    stage("Test Docs - Python ${PYTHON_VERSION}") {
        withWorkingDirectory {
            runCheck("${ACTIVATE} && make test-docs")
        }
    }
}

def deployPackage(Map options = [:]) {
    // Resolve the credential used to checkout the repo. This is typically the
    // "Github App Enterprise" credential configured in the Multibranch Pipeline
    // branch source. Same credentials are needed to push tags.
    def gitCredentialsId = options.gitCredentialsId ?: scm?.userRemoteConfigs?.getAt(0)?.credentialsId
    if (!gitCredentialsId) {
        error("deployPackage: No git credential available for pushing tags. " +
              "Either configure a credential on the Multibranch Pipeline branch source, " +
              "or pass github_credentials_id in the reusable_pipeline() config.")
    }

    stage("Tagging Version and Pushing") {
        withWorkingDirectory {
            withCredentials([gitUsernamePassword(credentialsId: gitCredentialsId)]) {
                sh "${ACTIVATE} && make validate-tag"
                sh "${ACTIVATE} && make check-release-tag"
                sh "${ACTIVATE} && make tag-version"
            }
        }
    }

    stage("Build Package - Python ${PYTHON_VERSION}") {
        withWorkingDirectory {
            sh "${ACTIVATE} && make build-package"
        }
    }

    stage("Deploy Package to Artifactory") {
        withWorkingDirectory {
            withCredentials([usernamePassword(
                credentialsId: 'artifactory_simsci',
                usernameVariable: 'PYPI_ARTIFACTORY_CREDENTIALS_USR',
                passwordVariable: 'PYPI_ARTIFACTORY_CREDENTIALS_PSW'
            )]) {
                sh "${ACTIVATE} && make deploy-package-artifactory"
            }
        }
    }
}

def deployDocs() {
    stage("Deploy Docs") {
        withWorkingDirectory {
            withEnv(["DOCS_ROOT_PATH=/mnt/team/simulation_science/pub/docs"]) {
                sh "${ACTIVATE} && make deploy-docs"
            }
        }
    }
}

def cleanup() {
    // `make clean` is path-relative, so it runs inside the package subdir.
    withWorkingDirectory { sh "make clean" }
    // CONDA_ENV_PATH is absolute; no working dir needed.
    // Remove the conda environment immediately to conserve local disk space.
    // Envs are built on local node storage, not shared NFS, so they must be
    // cleaned up by the build that created them.
    if (env.USE_UV_LOCK == 'true') {
        sh "rm -rf ${CONDA_ENV_PATH}"
    } else {
        sh "${env.ACTIVATE_BASE} && conda env remove -p ${CONDA_ENV_PATH} --yes || rm -rf ${CONDA_ENV_PATH}"
    }
    // cleanWs must run outside withWorkingDirectory: deleting the workspace while dir() is
    // still inside it causes a FileNotFoundException when dir() tries to restore its context.
    // deleteDirs: true ensures both WORKSPACE and WORKSPACE@tmp are cleaned.
    cleanWs(deleteDirs: true, disableDeferredWipeout: true)
}

def cleanupDebug() {
    // When DEBUG is enabled, only clean @tmp to preserve workspace for inspection
    withWorkingDirectory { sh "make clean" }
    sh "rm -rf '${WORKSPACE}@tmp'"
}
